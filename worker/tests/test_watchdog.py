import http.client
import importlib.util
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest


def load(name: str) -> ModuleType:
    """The worker is a set of scripts copied to the VM, not an installed package."""
    path = Path(__file__).parents[1] / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


watchdog = load("watchdog")


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def test_an_unrenewed_lease_releases_the_vm() -> None:
    clock, released = Clock(), []
    lease = watchdog.Lease(60, 3600, clock)
    watchdog.watch(lease, lambda: released.append(clock.now), clock.sleep)
    assert released == [60]


def test_the_release_is_tried_again_whatever_goes_wrong() -> None:
    clock, attempts = Clock(), []

    def release() -> None:
        attempts.append(clock.now)
        if len(attempts) < 3:
            raise http.client.BadStatusLine("garbage")

    watchdog.watch(watchdog.Lease(60, 3600, clock), release, clock.sleep)
    assert attempts == [60, 75, 90]


def test_renewing_does_not_move_the_hard_limit() -> None:
    clock, released = Clock(), []
    lease = watchdog.Lease(60, 300, clock)

    def renew_while_sleeping(seconds: float) -> None:
        clock.sleep(seconds)
        lease.renew(60)

    watchdog.watch(lease, lambda: released.append(clock.now), renew_while_sleeping)
    assert released == [300]


def test_the_hard_limit_can_only_come_closer() -> None:
    clock = Clock()
    lease = watchdog.Lease(60, 300, clock)
    lease.tighten(1000)
    assert lease.remaining()[1] == 300
    lease.tighten(100)
    assert lease.remaining()[1] == 100


def test_a_failed_release_is_retried_until_it_works() -> None:
    clock, attempts = Clock(), []

    def release() -> None:
        attempts.append(clock.now)
        if len(attempts) < 4:
            raise urllib.error.URLError("unreachable")

    watchdog.watch(watchdog.Lease(0, 10, clock), release, clock.sleep)
    assert len(attempts) == 4


@pytest.fixture
def base_url(tmp_path: Path) -> Iterator[str]:
    (tmp_path / "status.json").write_text('{"state": "running", "message": "Installing"}')
    server = watchdog.make_server(watchdog.Lease(60, 300, Clock()), tmp_path / "status.json", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def post(url: str, body: bytes) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body)) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        return error.code


def test_the_lease_is_renewed_over_http(base_url: str) -> None:
    assert post(f"{base_url}/lease", b'{"seconds": 120}') == 200
    assert post(f"{base_url}/limit", b'{"seconds": 90}') == 200
    with urllib.request.urlopen(f"{base_url}/status") as response:
        status = json.load(response)
    assert status["lease_seconds"] == 120
    assert status["limit_seconds"] == 90
    assert status["setup"]["message"] == "Installing"


@pytest.mark.parametrize(
    ("path", "body", "code"),
    [("/lease", b"{}", 400), ("/lease", b"junk", 400), ("/other", b'{"seconds": 1}', 404)],
)
def test_malformed_requests_change_nothing(
    base_url: str, path: str, body: bytes, code: int
) -> None:
    assert post(base_url + path, body) == code
