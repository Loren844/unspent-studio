"""Releases the Colab VM when the studio stops asking for it.

Runs on the VM, so it works when the computer that started the session has crashed, gone to sleep
or lost its network. The studio renews a short lease through its private tunnel. When the lease
runs out, or the session reaches its hard limit, the VM unassigns itself and stops costing units.

Only the standard library is used: this has to start before anything is installed.
"""

import argparse
import json
import logging
import os
import threading
import time
import urllib.request
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RETRY_SECONDS = 15
CHECK_SECONDS = 2

logger = logging.getLogger("watchdog")


class Lease:
    """The time left before the VM must go."""

    def __init__(
        self,
        lease_seconds: float,
        limit_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._expires = clock() + lease_seconds
        self._limit = clock() + limit_seconds

    def renew(self, seconds: float) -> None:
        with self._lock:
            self._expires = self._clock() + seconds

    def tighten(self, seconds: float) -> None:
        """Bring the hard limit closer. It can never be pushed back."""
        with self._lock:
            self._limit = min(self._limit, self._clock() + seconds)

    def remaining(self) -> tuple[float, float]:
        with self._lock:
            now = self._clock()
            return self._expires - now, self._limit - now

    def reason_to_stop(self) -> str | None:
        lease, limit = self.remaining()
        if limit <= 0:
            return "the session reached its hard limit"
        if lease <= 0:
            return "the studio stopped renewing its lease"
        return None


def make_server(lease: Lease, status_file: Path, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            left, limit = lease.remaining()
            try:
                setup = json.loads(status_file.read_text())
            except (FileNotFoundError, json.JSONDecodeError):
                setup = None
            self._reply({"lease_seconds": left, "limit_seconds": limit, "setup": setup})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", 0))
            try:
                seconds = float(json.loads(self.rfile.read(length))["seconds"])
            except (KeyError, TypeError, ValueError):
                self.send_error(400)
                return
            actions = {"/lease": lease.renew, "/limit": lease.tighten}
            action = actions.get(self.path)
            if action is None:
                self.send_error(404)
                return
            action(seconds)
            self._reply({})

        def _reply(self, content: dict[str, object]) -> None:
            body = json.dumps(content).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None:
            """Requests arrive every few seconds and are not worth logging."""

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def unassign(runtime_address: str) -> None:
    """Ask Colab to release this VM, like `google.colab.runtime.unassign()` does."""
    request = urllib.request.Request(f"http://{runtime_address}/unassign", method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        response.read()


def watch(lease: Lease, release: Callable[[], None], sleep: Callable[[float], None]) -> None:
    """Block until the VM has to go, then keep asking until Colab accepts."""
    while (reason := lease.reason_to_stop()) is None:
        sleep(CHECK_SECONDS)
    logger.warning("Releasing the VM: %s", reason)
    while True:
        try:
            release()
        except Exception:
            # Whatever went wrong, giving up would leave the VM running and spending.
            logger.exception("Release failed, trying again")
            sleep(RETRY_SECONDS)
        else:
            return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--lease", type=float, required=True)
    parser.add_argument("--limit", type=float, required=True)
    parser.add_argument("--status-file", type=Path, required=True)
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    # Only set for processes started from the notebook kernel, not from SSH.
    address = os.environ["TBE_RUNTIME_ADDR"]

    lease = Lease(arguments.lease, arguments.limit)
    server = make_server(lease, arguments.status_file, arguments.port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    logger.info("Watching: lease %.0f s, limit %.0f s", arguments.lease, arguments.limit)
    watch(lease, lambda: unassign(address), time.sleep)


if __name__ == "__main__":
    main()
