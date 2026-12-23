import json
import re
from pathlib import Path

import pytest
from studio_cli.main import app
from typer.testing import CliRunner

runner = CliRunner()


@pytest.fixture(autouse=True)
def _simulated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNSPENT_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("UNSPENT_PROVIDER", "simulated")
    monkeypatch.setenv("COLUMNS", "200")


def run(*arguments: str, code: int = 0, answers: str = "") -> str:
    result = runner.invoke(app, arguments, input=answers)
    assert result.exit_code == code, result.output
    return result.output


@pytest.fixture
def storyboard(tmp_path: Path) -> Path:
    path = tmp_path / "scenes.json"
    path.write_text(json.dumps([{"narration": "One line.", "image_prompt": "A pool"}]))
    return path


def test_a_project_can_be_created_filled_and_listed(storyboard: Path) -> None:
    assert "tide-pools" in run("new", "Tide pools")
    assert "Saved 1 scenes" in run("storyboard", "tide-pools", str(storyboard))
    assert "One line." in run("show", "tide-pools")
    assert "Tide pools" in run("list")


def test_a_bad_storyboard_names_the_problem(tmp_path: Path) -> None:
    run("new", "Tide pools")
    path = tmp_path / "bad.json"
    path.write_text('[{"narration": "No image prompt"}]')
    assert "0.image_prompt Field required" in run("storyboard", "tide-pools", str(path), code=1)


def test_nothing_starts_when_the_estimate_is_refused(storyboard: Path) -> None:
    run("new", "Tide pools")
    run("storyboard", "tide-pools", str(storyboard))
    output = run("keyframes", "tide-pools", code=1, answers="n\n")
    assert "1 keyframes on L4" in output
    assert "pending" in run("show", "tide-pools")


def test_errors_say_what_to_do() -> None:
    output = run("voice", "nope", code=1)
    assert "no project named 'nope'" in output
    assert "List projects" in output
    assert "Traceback" not in output


@pytest.mark.models
@pytest.mark.media
def test_the_demo_command_produces_a_video() -> None:
    output = run("demo")
    match = re.search(r"^/.*\.mp4$", output, re.MULTILINE)
    assert match, output
    assert Path(match.group()).stat().st_size > 100_000
