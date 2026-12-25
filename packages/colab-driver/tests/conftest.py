import json
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from studio_colab import provider as provider_module
from studio_colab.provider import ColabProvider
from studio_colab.tunnel import free_port
from studio_testing.colab import FakeColab, comfy_service, make_provider, runtime_service, serve


@pytest.fixture
def colab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeColab]:
    home = tmp_path / "colab"
    monkeypatch.setenv("FAKE_COLAB_HOME", str(home))

    colab = FakeColab(home)
    colab.install()
    comfy_port, watchdog_port = free_port(), free_port()
    monkeypatch.setattr(provider_module, "COMFY_PORT", comfy_port)
    monkeypatch.setattr(provider_module, "WATCHDOG_PORT", watchdog_port)
    runtime = serve(runtime_service(colab))
    comfy = serve(comfy_service(colab), comfy_port)
    initial = {
        "balance": 80.0,
        "rate": 2.0,
        "sessions": [],
        "log": [],
        "refused_gpus": [],
        "slow_gpus": [],
        "late_seconds": 0,
        "retry_is_refused": False,
        "broken_gpus": [],
        "short_gpus": [],
        "failing_stops": 0,
        "failing_lists": 0,
        "broken_kernel": False,
        "offline": False,
        "setup_result": {"state": "ready", "message": "Ready"},
        "runtime_address": f"127.0.0.1:{runtime.server_port}",
    }
    colab.state_path.write_text(json.dumps(initial))
    if shutil.which("ssh-keygen"):
        subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(home / "host_key")],
            check=True,
        )
    yield colab
    runtime.shutdown()
    comfy.shutdown()
    subprocess.run(["pkill", "-f", str(home)], check=False)


@pytest.fixture
def provider(colab: FakeColab, tmp_path: Path) -> Iterator[ColabProvider]:
    provider = make_provider(colab, tmp_path / "state")
    yield provider
    colab.configure(failing_stops=0)
    provider.stop()
