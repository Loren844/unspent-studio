import json
import re
import signal
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest
from studio_cli.main import app
from studio_colab.api import RuntimeApi, load_api
from studio_colab.cli import ColabCli, Usage
from studio_core.compute.base import StopNotConfirmedError
from studio_core.compute.fake import FakeProvider
from studio_core.fingerprints import voice_fingerprint
from studio_core.media import ffmpeg
from studio_core.schema import AssetState, Project, TimedAsset
from studio_core.store import ProjectStore
from studio_pipeline.jobs import JobFiles, JobKind, JobState, new_job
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
    # Commands run inside this process, which must stay interruptible.
    for signum, handler in handlers.items():
        signal.signal(signum, handler)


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


def test_a_keyframe_is_approved_by_its_exact_picture(storyboard: Path) -> None:
    run("new", "Tide pools")
    run("storyboard", "tide-pools", str(storyboard))
    run("keyframes", "tide-pools", "--yes")
    assert "Name the exact keyframe" in run("review", "tide-pools", "--approve", "s1", code=1)
    older = run("review", "tide-pools", "--approve", "s1=0123456789abcdef", code=1)
    assert "No decision was recorded" in " ".join(older.split())
    listed = re.search(r"^s1=\w+$", run("review", "tide-pools", "--list"), re.MULTILINE)
    assert listed
    assert "Approved 1" in run("review", "tide-pools", "--approve", listed.group())


def test_errors_say_what_to_do() -> None:
    output = run("voice", "nope", code=1)
    assert "no project named 'nope'" in output
    assert "List projects" in output
    assert "Traceback" not in output


def test_the_voice_follows_the_language_of_the_project() -> None:
    run("new", "Tide pools")
    run("settings", "tide-pools", "--language", "fr", "--captions", "off")
    output = run("settings", "tide-pools", "--voice", "am-michael", code=1)
    assert "ff-siwis" in output


@pytest.mark.media
def test_a_voice_is_only_cloned_after_a_yes(tmp_path: Path) -> None:
    sample = tmp_path / "me.wav"
    ffmpeg(["-f", "lavfi", "-i", "sine=d=4", str(sample)])
    add = ("voices", "add", str(sample), "--name", "Me", "--transcript", "Hello there")
    assert "without consent" in run(*add, code=1, answers="n\n")
    assert "cloned" not in run("voices", "list")
    added = re.search(r"Added (me-\w+)", run(*add, answers="y\n"))
    assert added
    run("new", "Tide pools")
    run("settings", "tide-pools", "--voice", added.group(1))
    assert "Removed" in run("voices", "remove", added.group(1))


@pytest.mark.media
def test_the_doctor_accepts_this_machine() -> None:
    assert "draws captions" in run("doctor")


def test_the_doctor_explains_what_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    output = run("doctor", code=1)
    assert "ffmpeg is not installed" in output
    assert "Install the OpenSSH client" in output


def test_account_and_stop_report_the_simulated_provider() -> None:
    assert "Running: nothing" in run("account")
    assert "no machine started by this studio" in run("stop")


@pytest.mark.models
@pytest.mark.media
def test_the_demo_command_produces_a_video() -> None:
    output = run("demo")
    match = re.search(r"^/.*\.mp4$", output, re.MULTILINE)
    assert match, output
    assert Path(match.group()).stat().st_size > 100_000


def test_showing_a_project_closes_a_job_left_by_a_crash(storyboard: Path, tmp_path: Path) -> None:
    run("new", "Tide pools")
    run("storyboard", "tide-pools", str(storyboard))
    store = ProjectStore(tmp_path / "projects")
    store.update("tide-pools", lambda p: setattr(p.scenes[0].image, "state", AssetState.QUEUED))
    files = JobFiles(store.folder("tide-pools"))
    job = new_job("tide-pools", JobKind.KEYFRAMES, 1)
    files.save(job)

    assert "queued" not in run("show", "tide-pools")
    assert files.get(job.id).state is JobState.INTERRUPTED


def test_a_machine_that_may_still_run_is_explained_once(
    storyboard: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run("new", "Tide pools")
    run("storyboard", "tide-pools", str(storyboard))

    def stop(_: FakeProvider) -> None:
        raise StopNotConfirmedError("No L4 right now.", hint="Try again later.")

    monkeypatch.setattr(FakeProvider, "stop", stop)
    output = run("keyframes", "tide-pools", "--yes", code=1)
    assert output.count("No L4 right now. Try again later.") == 1
    assert "stop not confirmed" in output


def test_the_colab_api_is_only_connected_after_a_yes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    enabled: list[RuntimeApi] = []

    def enable(api: RuntimeApi) -> None:
        enabled.append(api)

    monkeypatch.setattr(ColabCli, "usage", lambda _: Usage(100, 0, 0))
    monkeypatch.setattr(RuntimeApi, "enable", enable)
    state = tmp_path / "state" / "unspent-studio"

    assert "Billing is not touched" in run("connect", "my-project", code=1, answers="n\n")
    assert not enabled
    assert load_api(state) is None

    assert "Balance: 100 units" in run("connect", "my-project", answers="y\n")
    assert len(enabled) == 1
    assert load_api(state) is not None


def test_a_scene_too_long_for_a_clip_is_announced_before_its_keyframe(
    storyboard: Path, tmp_path: Path
) -> None:
    run("new", "Tide pools")
    run("storyboard", "tide-pools", str(storyboard))

    def record(project: Project) -> None:
        scene = project.scenes[0]
        scene.voice = TimedAsset(
            state=AssetState.DONE,
            path="assets/s1/voice.wav",
            fingerprint=voice_fingerprint(project, scene),
            media_seconds=30,
        )

    recording = tmp_path / "projects" / "tide-pools" / "assets" / "s1" / "voice.wav"
    recording.parent.mkdir(parents=True)
    recording.touch()
    ProjectStore(tmp_path / "projects").update("tide-pools", record)
    assert "Scene 1 is too long" in run("show", "tide-pools")


def test_a_busy_port_is_explained_before_the_studio_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("studio_cli.main.WEB_BUILD", tmp_path)
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        output = run("ui", "--no-browser", f"--port={port}", code=1)
    assert f"Port {port} is already in use" in output
    assert "runs on" not in output
