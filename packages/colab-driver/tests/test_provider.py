import subprocess
import time
from pathlib import Path

import pytest
from studio_colab import provider as provider_module
from studio_colab.provider import ColabProvider
from studio_core.compute.base import (
    ComputeError,
    ConnectionLostError,
    Gpu,
    GpuUnavailableError,
    ImageTask,
    InsufficientUnitsError,
    SessionLimits,
    SessionState,
    StopNotConfirmedError,
    TaskState,
    VideoTask,
)
from studio_core.errors import NotReadyError
from studio_core.models import ImageModel, VideoModel
from studio_testing.colab import FakeColab, make_provider

IMAGE = ImageTask("s1", ImageModel.FLUX2_KLEIN, "A pool", 1088, 1920, 7)
LIMITS = SessionLimits(max_minutes=60, max_units=10)

needs_sshd = pytest.mark.skipif(
    not Path("/usr/sbin/sshd").exists(), reason="simulating the VM needs an SSH server"
)


def start(provider: ColabProvider, gpu: Gpu = Gpu.L4, limits: SessionLimits = LIMITS) -> list[str]:
    messages: list[str] = []
    provider.start(gpu, [IMAGE], limits, messages.append)
    return messages


@needs_sshd
def test_a_whole_session_from_start_to_confirmed_stop(
    colab: FakeColab, provider: ColabProvider, tmp_path: Path
) -> None:
    messages = start(provider)
    assert messages[-1] == "Ready"
    assert provider.status().state is SessionState.READY
    assert provider.status().units_per_hour == 2.0

    image = provider.submit(IMAGE)
    assert provider.poll(image).state is TaskState.DONE
    assert provider.poll(image).compute_seconds == 12
    provider.download(image, tmp_path / "result.png")
    assert (tmp_path / "result.png").read_bytes() == b"result"

    clip = VideoTask(
        "s1", VideoModel.WAN22, "Push in", tmp_path / "result.png", frames=49, fps=16, seed=3
    )
    workflow = colab.comfy_jobs[provider.submit(clip)]["workflow"]
    canvas = next(node for node in workflow.values() if node["class_type"] == "WanImageToVideo")
    assert canvas["inputs"]["length"] == 49
    assert canvas["inputs"]["width"] == 480
    assert b"result" in colab.uploads[0]

    assert provider.stop().state is SessionState.STOPPED
    assert colab.state["sessions"] == []
    assert colab.state["log"][0] == "new L4"
    assert "self-release" not in colab.state["log"]


@needs_sshd
def test_the_vm_releases_itself_when_this_machine_disappears(
    colab: FakeColab, provider: ColabProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(provider_module, "LEASE_SECONDS", 3)
    start(provider)
    time.sleep(1)  # Let the first short lease replace the longer one used during setup.
    # Same effect as a power cut: no more renewals, no stop command.
    provider._closing.set()
    assert colab.wait_until_released(timeout=15)
    assert colab.state["log"] == ["new L4", "self-release"]


@needs_sshd
def test_the_vm_enforces_the_unit_limit_on_its_own(
    colab: FakeColab, provider: ColabProvider
) -> None:
    colab.configure(rate=3600.0)  # One unit per second.
    start(provider, limits=SessionLimits(max_minutes=60, max_units=8))
    assert colab.wait_until_released(timeout=15)
    assert colab.state["log"][-1] == "self-release"


@needs_sshd
def test_a_dropped_connection_is_reopened(
    colab: FakeColab, provider: ColabProvider, tmp_path: Path
) -> None:
    start(provider)
    image = provider.submit(IMAGE)
    colab.drop_connections()
    assert provider.poll(image).state is TaskState.DONE
    provider.download(image, tmp_path / "result.png")
    assert (tmp_path / "result.png").is_file()


@needs_sshd
def test_a_lost_vm_is_reported_and_still_stopped(colab: FakeColab, provider: ColabProvider) -> None:
    start(provider)
    image = provider.submit(IMAGE)
    colab.configure(offline=True)
    colab.drop_connections()
    with pytest.raises(ConnectionLostError, match="Finished files are safe"):
        provider.poll(image)
    assert provider.status().state is SessionState.LOST
    provider.stop()
    assert colab.state["sessions"] == []


@needs_sshd
def test_a_failed_setup_releases_the_vm(colab: FakeColab, provider: ColabProvider) -> None:
    colab.configure(setup_result={"state": "failed", "message": "disk full"})
    with pytest.raises(ComputeError, match="disk full"):
        start(provider)
    assert colab.state["sessions"] == []


@needs_sshd
def test_interrupting_the_setup_releases_the_vm(colab: FakeColab, provider: ColabProvider) -> None:
    def interrupt(message: str) -> None:
        if message == "Ready":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        provider.start(Gpu.L4, [IMAGE], LIMITS, interrupt)
    assert colab.state["sessions"] == []


@needs_sshd
def test_the_hugging_face_token_only_travels_through_stdin(
    colab: FakeColab,
    provider: ColabProvider,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    clip = VideoTask("s1", VideoModel.LTX25, "Pan", tmp_path / "k.png", frames=49, fps=24, seed=3)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    with pytest.raises(NotReadyError, match="Accept its license"):
        provider.start(Gpu.L4, [clip], LIMITS, lambda _: None)
    assert colab.state["log"] == []

    monkeypatch.setenv("HF_TOKEN", "hf_test")
    provider.start(Gpu.L4, [clip], LIMITS, lambda _: None)
    received = colab.home / "bootstrap-token"
    assert received.read_text() == "hf_test"
    leaks = [
        path
        for path in tmp_path.rglob("*")
        if path.is_file() and path != received and b"hf_test" in path.read_bytes()
    ]
    assert leaks == []
    assert "hf_test" not in caplog.text


def test_the_free_tier_is_refused_before_any_vm_exists(
    colab: FakeColab, provider: ColabProvider
) -> None:
    colab.configure(balance=0.0)
    with pytest.raises(InsufficientUnitsError, match="not allowed on the free tier"):
        start(provider)
    assert colab.state["log"] == []


def test_a_refused_gpu_is_reported_as_unavailable(
    colab: FakeColab, provider: ColabProvider
) -> None:
    colab.configure(refused_gpus=["A100"])
    with pytest.raises(GpuUnavailableError, match="no A100"):
        start(provider, Gpu.A100)


def test_a_vm_created_by_a_timed_out_request_is_released(
    colab: FakeColab, provider: ColabProvider
) -> None:
    colab.configure(slow_gpus=["A100"])
    with pytest.raises(GpuUnavailableError):
        start(provider, Gpu.A100)
    assert colab.state["log"] == ["new A100", "stop m-s-0"]
    assert colab.state["sessions"] == []


def test_a_vm_that_appears_late_is_still_released(
    colab: FakeColab, provider: ColabProvider
) -> None:
    colab.configure(slow_gpus=["A100"], late_seconds=1)
    with pytest.raises(GpuUnavailableError):
        start(provider, Gpu.A100)
    assert colab.state["log"] == ["new A100", "stop m-s-0"]


def test_an_allocation_nobody_can_confirm_is_reported_and_blocks_the_next_one(
    colab: FakeColab, provider: ColabProvider
) -> None:
    colab.configure(slow_gpus=["A100"], late_seconds=6)
    with pytest.raises(StopNotConfirmedError):
        start(provider, Gpu.A100)
    with pytest.raises(StopNotConfirmedError):
        start(provider)
    assert colab.state["log"] == ["new A100"]
    time.sleep(1.5)
    provider.stop()
    assert colab.state["sessions"] == []


def test_a_plain_refusal_leaves_nothing_to_look_for(
    colab: FakeColab, provider: ColabProvider, tmp_path: Path
) -> None:
    colab.configure(refused_gpus=["A100"])
    with pytest.raises(GpuUnavailableError):
        start(provider, Gpu.A100)
    assert not (tmp_path / "state" / "colab-session.json").exists()


@needs_sshd
def test_reconnecting_never_creates_a_vm(colab: FakeColab, provider: ColabProvider) -> None:
    start(provider)
    image = provider.submit(IMAGE)
    # Colab took the machine back.
    colab.configure(sessions=[])
    colab.drop_connections()
    with pytest.raises(ConnectionLostError):
        provider.poll(image)
    assert colab.state["log"] == ["new L4"]


@needs_sshd
def test_a_dead_watchdog_ends_the_session(
    colab: FakeColab, provider: ColabProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(provider_module, "LEASE_SECONDS", 2)
    monkeypatch.setattr(provider_module, "_SETUP_LEASE_SECONDS", 60)
    start(provider)
    subprocess.run(["pkill", "-KILL", "-f", f"{colab.home}/vm/content/watchdog.py"], check=True)
    deadline = time.monotonic() + 20
    while provider.status().state is SessionState.READY:
        assert time.monotonic() < deadline
        time.sleep(0.1)
    with pytest.raises(ConnectionLostError):
        provider.submit(IMAGE)


@needs_sshd
def test_the_limit_stays_safe_when_another_session_is_open(
    colab: FakeColab, provider: ColabProvider
) -> None:
    mine = {"name": "notebook", "endpoint": "m-s-user", "gpu": "L4"}
    colab.configure(sessions=[mine], rate=10.0)
    start(provider)
    # 10 units an hour each. The account only shows the total, which can only stop us early.
    assert provider.status().units_per_hour == 20
    provider.stop()
    assert colab.state["sessions"] == [mine]


@needs_sshd
def test_another_process_can_stop_a_vm_this_one_never_saw(
    colab: FakeColab, provider: ColabProvider, tmp_path: Path
) -> None:
    witness = make_provider(colab, tmp_path / "state")
    start(provider)
    witness.stop()
    assert colab.state["sessions"] == []


@needs_sshd
def test_a_new_session_first_releases_the_one_left_by_a_crash(
    colab: FakeColab, provider: ColabProvider, tmp_path: Path
) -> None:
    crashed = make_provider(colab, tmp_path / "state")
    start(crashed)
    crashed._closing.set()
    messages = start(provider)
    assert messages[0] == "Releasing the machine of an earlier session"
    assert len(colab.state["sessions"]) == 1
    assert [entry.split()[0] for entry in colab.state["log"]] == ["new", "stop", "new"]
    crashed._disconnect()


def test_a_vm_without_a_watchdog_is_never_kept(colab: FakeColab, provider: ColabProvider) -> None:
    colab.configure(broken_kernel=True)
    with pytest.raises(ComputeError, match="watchdog did not start"):
        start(provider)
    assert colab.state["sessions"] == []


def test_sessions_opened_by_the_user_are_left_alone(
    colab: FakeColab, provider: ColabProvider
) -> None:
    mine = {"name": "notebook", "endpoint": "m-s-user", "gpu": "L4"}
    colab.configure(sessions=[mine], broken_kernel=True)
    with pytest.raises(ComputeError):
        start(provider)
    assert colab.state["sessions"] == [mine]


def test_stopping_is_retried_until_it_is_confirmed(
    colab: FakeColab, provider: ColabProvider
) -> None:
    colab.configure(broken_kernel=True, failing_stops=3)
    with pytest.raises(ComputeError, match="watchdog did not start"):
        start(provider)
    assert colab.state["sessions"] == []


def test_an_unconfirmed_stop_is_an_error_and_can_be_retried_later(
    colab: FakeColab, provider: ColabProvider, tmp_path: Path
) -> None:
    colab.configure(broken_kernel=True, failing_stops=99)
    with pytest.raises(StopNotConfirmedError, match="colab sessions"):
        start(provider)
    assert len(colab.state["sessions"]) == 1

    colab.configure(failing_stops=0)
    successor = make_provider(colab, tmp_path / "state")
    successor.stop()
    assert colab.state["sessions"] == []


def test_the_account_reports_why_it_is_unreachable(
    colab: FakeColab, provider: ColabProvider
) -> None:
    assert provider.account().balance == 80.0
    (colab.home / "colab").write_text(
        "#!/bin/sh\necho 'google.auth credentials missing' >&2\nexit 1"
    )
    account = provider.account()
    assert not account.connected
    assert "sign-in link" in (account.problem or "")
