"""A simulated Colab account and the services running on its VM."""

import getpass
import importlib.util
import json
import stat
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from studio_colab.cli import ColabCli
from studio_colab.provider import ColabProvider


class FakeColab:
    """The simulated account: its state, its VM and the services on that VM."""

    def __init__(self, home: Path) -> None:
        (home / "vm").mkdir(parents=True)
        self.home = home
        self.state_path = home / "state.json"
        self.comfy_jobs: dict[str, dict[str, Any]] = {}
        self.uploads: list[bytes] = []

    def install(self) -> None:
        """Create the `colab` program that stands in for the real one."""
        spec = importlib.util.find_spec("studio_testing.fake_colab")
        assert spec is not None
        program = self.home / "colab"
        program.write_text(f'#!/bin/sh\nexec {sys.executable} {spec.origin} "$@"\n')
        program.chmod(program.stat().st_mode | stat.S_IXUSR)

    @property
    def state(self) -> dict[str, Any]:
        state: dict[str, Any] = json.loads(self.state_path.read_text())
        return state

    def configure(self, **changes: object) -> None:
        temporary = self.state_path.with_suffix(".test")
        temporary.write_text(json.dumps({**self.state, **changes}))
        temporary.replace(self.state_path)

    def wait_until_released(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while self.state["sessions"]:
            if time.monotonic() > deadline:
                return False
            time.sleep(0.1)
        return True

    def drop_connections(self) -> None:
        """Kill the SSH client, which looks the same as a network failure."""
        key = self.home.parent / "state" / "ssh"
        subprocess.run(["pkill", "-KILL", "-f", str(key)], check=True)


def serve(handler: type[BaseHTTPRequestHandler], port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def runtime_service(colab: FakeColab) -> type[BaseHTTPRequestHandler]:
    """The endpoint Colab gives a VM to release itself."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            assert self.path == "/unassign"
            colab.configure(sessions=[], log=[*colab.state["log"], "self-release"])
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_: object) -> None: ...

    return Handler


def comfy_service(colab: FakeColab) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.startswith("/view"):
                self._reply(b"result")
                return
            job = colab.comfy_jobs.get(self.path.rsplit("/", 1)[-1])
            self._reply(json.dumps(job or {}).encode(), 200 if job else 404)

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/upload/image":
                colab.uploads.append(body)
                self._reply(b'{"name": "keyframe.png"}')
                return
            handle = f"job-{len(colab.comfy_jobs)}"
            colab.comfy_jobs[handle] = {
                "status": "completed",
                "execution_start_time": 1000,
                "execution_end_time": 13_000,
                "workflow": json.loads(body)["prompt"],
                "preview_output": {"filename": "a.png", "subfolder": "studio", "type": "output"},
            }
            self._reply(json.dumps({"prompt_id": handle}).encode())

        def _reply(self, body: bytes, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None: ...

    return Handler


def make_provider(colab: FakeColab, state: Path) -> ColabProvider:
    return ColabProvider(
        state,
        cli=ColabCli(str(colab.home / "colab"), sessions_file=colab.home / "sessions.json"),
        sleep=lambda seconds: time.sleep(min(seconds, 0.2)),
        ssh_user=getpass.getuser(),
        reconnect_seconds=8,
        renew_seconds=0.5,
    )
