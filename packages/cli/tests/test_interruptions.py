"""Real processes, really interrupted: the machine must be released every time."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from studio_core.schema import SceneDraft
from studio_pipeline.factory import build_studio
from studio_pipeline.jobs import JobState
from studio_pipeline.settings import ProviderId, Settings
from studio_pipeline.studio import Studio


def unspent(home: Path, *arguments: str) -> subprocess.Popen[str]:
    environment = {
        **os.environ,
        "UNSPENT_HOME": str(home),
        "XDG_STATE_HOME": str(home / "state"),
        "UNSPENT_PROVIDER": "simulated",
    }
    return subprocess.Popen(
        [sys.executable, "-c", "from studio_cli.main import app; app()", *arguments],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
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
def test_the_machine_is_released_when_the_client_goes_away(studio: Studio, ending: str) -> None:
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
    [final] = studio.jobs("tide-pools")
    assert final.state is JobState.CANCELLED
    assert final.session
    assert final.session.stopped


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
    assert process.returncode == 130, output
    [final] = studio.jobs("tide-pools")
    assert final.state is JobState.CANCELLED
    assert final.session
    assert final.session.stopped
