import signal
from collections.abc import Iterator
from pathlib import Path

import pytest
from PIL import Image
from studio_cli.main import app
from typer.testing import CliRunner

runner = CliRunner()


@pytest.fixture(autouse=True)
def _simulated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("UNSPENT_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("UNSPENT_PROVIDER", "simulated")
    monkeypatch.setenv("COLUMNS", "200")
    stops = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    handlers = {signum: signal.getsignal(signum) for signum in stops}
    yield
    for signum, handler in handlers.items():
        signal.signal(signum, handler)


def run(*arguments: str, code: int = 0, answers: str = "") -> str:
    result = runner.invoke(app, arguments, input=answers)
    assert result.exit_code == code, result.output
    return result.output


def test_3d_cli_full_resin_and_fdm_flow(tmp_path: Path) -> None:
    photo = tmp_path / "hero.png"
    Image.new("RGB", (128, 128), (150, 90, 60)).save(photo)

    assert "orc-warlord" in run("3d", "new", "Orc Warlord", "--mode", "print-resin")
    assert "pixal3d-print" in run("3d", "add-view", "orc-warlord", "front", str(photo))
    assert "pixal3d-multiview-print" in run("3d", "add-view", "orc-warlord", "back", str(photo))
    # Refusing confirmation stops before starting
    assert "units" in run("3d", "render", "orc-warlord", code=1, answers="n\n")
    # Approving generates GLB + STL + 3MF
    out = run("3d", "render", "orc-warlord", "--yes")
    assert "STL/3MF" in out
    assert "watertight" in run("3d", "show", "orc-warlord")
    assert "orc-warlord" in run("3d", "list")

    # Switch to FDM 0.2mm locally (0 CU) and re-prepare
    run(
        "3d",
        "settings",
        "orc-warlord",
        "--mode",
        "print-fdm",
        "--scale",
        "50mm",
        "--base",
        "50mm",
        "--nozzle-mm",
        "0.2",
    )
    prep = run("3d", "print-prep", "orc-warlord")
    assert "FDM" in prep
    assert ".stl" in prep and ".3mf" in prep


def test_3d_cli_demo_builds_figurine_at_zero_cu() -> None:
    out = run("3d", "demo", "--mode", "print-resin")
    assert "Demo figurine ready" in out
    assert ".stl" in out
    assert ".3mf" in out
