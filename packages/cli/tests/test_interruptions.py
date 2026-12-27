"""Real processes, really interrupted: the machine must be released every time."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from studio_core.schema import SceneDraft
from studio_pipeline.background import Reply, Request, Work
from studio_pipeline.factory import build_studio
from studio_pipeline.jobs import JobState
from studio_pipeline.quotes import RenderKind
from studio_pipeline.settings import ProviderId, Settings
from studio_pipeline.studio import Studio
from websockets.sync.client import connect
from websockets.typing import Origin

LAUNCH = "from studio_cli.main import app; app()"


def unspent(home: Path, *arguments: str, launch: str = LAUNCH) -> subprocess.Popen[str]:
    environment = {
        **os.environ,
        "UNSPENT_HOME": str(home),
        "XDG_STATE_HOME": str(home / "state"),
        "UNSPENT_PROVIDER": "simulated",
    }
    return subprocess.Popen(
        [sys.executable, "-c", launch, *arguments],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT if "ui" in arguments else None,
        text=True,
        env=environment,
    )


def wait_for_machine(studio: Studio) -> None:
    deadline = time.monotonic() + 30
    while not any(job.session for job in studio.jobs("tide-pools")):
        assert time.monotonic() < deadline
        time.sleep(0.05)


class Server:
    def __init__(self, home: Path) -> None:
        self.process = unspent(home, "mcp")
        client = {"name": "test", "version": "1"}
        setup = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": client}
        self.request("initialize", setup)
        self._send({"method": "notifications/initialized"})

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._send({"id": 1, "method": method, "params": params})
        assert self.process.stdout
        reply: dict[str, Any] = json.loads(self.process.stdout.readline())
        return reply

    def call(self, tool: str, **arguments: Any) -> dict[str, Any]:
        reply = self.request("tools/call", {"name": tool, "arguments": arguments})
        content: dict[str, Any] = reply["result"]["structuredContent"]
        return content

    def _send(self, message: dict[str, Any]) -> None:
        assert self.process.stdin
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self.process.stdin.flush()


@pytest.fixture
def studio(tmp_path: Path) -> Studio:
    settings = Settings(tmp_path, tmp_path / "state", ProviderId.SIMULATED)
    studio = build_studio(settings)
    created = studio.create_project("Tide pools")
    scenes = [SceneDraft(narration="A line.", image_prompt=f"Pool {n}") for n in range(20)]
    studio.edit("tide-pools", created.etag, scenes=scenes)
    return studio


@pytest.mark.parametrize("ending", ["closed", "terminated"])
def test_work_goes_on_without_the_client_until_it_is_cancelled(studio: Studio, ending: str) -> None:
    server = Server(studio.settings.home)
    cost = server.call("estimate_cost", project_id="tide-pools", kind="keyframes")
    server.call(
        "render_keyframes",
        project_id="tide-pools",
        quote_id=cost["quote_id"],
        max_units=cost["suggested_max_units"],
        user_confirmed=True,
    )
    wait_for_machine(studio)

    if ending == "closed":
        assert server.process.stdin
        server.process.stdin.close()
    else:
        server.process.send_signal(signal.SIGTERM)

    server.process.wait(timeout=20)
    [job] = studio.jobs("tide-pools")
    assert job.state is JobState.RUNNING
    output, _ = unspent(studio.settings.home, "cancel", "tide-pools").communicate(timeout=30)
    assert "Stopped" in output
    [final] = studio.jobs("tide-pools")
    assert final.state is JobState.CANCELLED
    assert final.session
    assert final.session.stopped


def test_the_output_of_a_library_does_not_disturb_work_in_the_background(tmp_path: Path) -> None:
    # Written to the file descriptor itself, as C libraries and child processes do.
    noisy = """
import os, pathlib, time
import studio_cli.main as m
begin, finish = m.begin, m.Studio.finish
def noisy_begin(*arguments):
    os.write(1, b"Loading\\n")
    return begin(*arguments)
def noisy_finish(studio):
    while not pathlib.Path(os.environ["UNSPENT_HOME"], "gone").exists():
        time.sleep(0.05)
    os.write(1, b"Loaded\\n")
    finish(studio)
m.begin, m.Studio.finish = noisy_begin, noisy_finish
m.app()
"""
    worker = unspent(tmp_path, "worker", launch=noisy)
    assert worker.stdin
    assert worker.stdout
    worker.stdin.write(Request(project_id="missing", work=Work.VOICE).model_dump_json())
    worker.stdin.close()
    reply = Reply.model_validate_json(worker.stdout.readline())
    assert "missing" in (reply.error or "")
    worker.stdout.close()
    (tmp_path / "gone").touch()
    assert worker.wait(timeout=20) == 0


@pytest.mark.parametrize("pause", [0, 0.002, 0.05])
@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_an_interrupted_command_releases_the_machine_first(
    studio: Studio, signum: int, pause: float
) -> None:
    process = unspent(studio.settings.home, "keyframes", "tide-pools", "--yes")
    wait_for_machine(studio)
    process.send_signal(signum)
    time.sleep(pause)
    # An impatient second Ctrl+C must not cut the release short.
    process.send_signal(signal.SIGINT)
    output, _ = process.communicate(timeout=20)
    # Python itself dies of a signal received after its last line, once everything is released.
    assert process.returncode in (130, -signal.SIGINT), output
    [final] = studio.jobs("tide-pools")
    assert final.state is JobState.CANCELLED
    assert final.session
    assert final.session.stopped


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_the_web_studio_ends_cleanly_with_a_page_open(studio: Studio, signum: int) -> None:
    port = free_port()
    # The pages themselves are not needed, and may not be built where these tests run.
    launch = "import studio_cli.main as m; m.WEB_BUILD = m.Path(); m.app()"
    process = unspent(studio.settings.home, "ui", "--no-browser", f"--port={port}", launch=launch)
    address = f"localhost:{port}"
    wait_for_server(f"http://{address}/api/compute")
    with connect(f"ws://{address}/api/events", origin=Origin(f"http://{address}")):
        quote = studio.quote("tide-pools", RenderKind.KEYFRAMES)
        body = {"kind": "keyframes", "quote_id": quote.id, "gpu": quote.gpu, "max_units": 5}
        url = f"http://{address}/api/projects/tide-pools/render"
        assert httpx.post(url, json=body, timeout=20).is_success
        wait_for_machine(studio)
        process.send_signal(signum)
        time.sleep(0.1)
        process.send_signal(signal.SIGINT)
        output, _ = process.communicate(timeout=20)
    assert process.returncode == 0, output
    assert "Traceback" not in output
    [final] = studio.jobs("tide-pools")
    assert final.state is JobState.CANCELLED
    assert final.session
    assert final.session.stopped


def wait_for_server(url: str) -> None:
    deadline = time.monotonic() + 30
    while True:
        try:
            httpx.get(url)
        except httpx.TransportError:
            assert time.monotonic() < deadline
            time.sleep(0.1)
        else:
            return


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])
