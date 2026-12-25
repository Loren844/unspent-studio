"""VMs requested through the public Colab API."""

import time
from pathlib import Path

import pytest
from studio_colab import api as api_module
from studio_colab.api import RuntimeApi, load_api, save_project
from studio_colab.cli import ColabCli
from studio_colab.provider import ColabProvider, SessionRecord
from studio_core.compute.base import (
    ComputeError,
    Gpu,
    GpuUnavailableError,
    ImageTask,
    MachineState,
    SessionLimits,
    SessionState,
    StopNotConfirmedError,
)
from studio_core.models import ImageModel
from studio_testing.colab import FakeColab, FakeRuntimes, make_provider

IMAGE = ImageTask("s1", ImageModel.FLUX2_KLEIN, "A pool", 1088, 1920, 7)
LIMITS = SessionLimits(max_minutes=60, max_units=10)
SHORTAGE = {"error": {"code": 9, "details": [{"reason": "NO_RUNTIMES"}]}}
NOTEBOOK = {"name": "?", "endpoint": "m-s-notebook", "gpu": "L4"}


@pytest.fixture
def runtimes(colab: FakeColab) -> FakeRuntimes:
    return FakeRuntimes(colab)


@pytest.fixture
def provider(colab: FakeColab, tmp_path: Path, runtimes: FakeRuntimes) -> ColabProvider:
    return make_provider(colab, tmp_path / "state", runtimes)


def start(provider: ColabProvider, gpu: Gpu = Gpu.L4) -> None:
    provider.start(gpu, [IMAGE], LIMITS, lambda _: None)


def has_record(tmp_path: Path) -> bool:
    return (tmp_path / "state" / "colab-session.json").exists()


@pytest.mark.skipif(not Path("/usr/sbin/sshd").exists(), reason="needs an SSH server")
def test_a_whole_session_leaves_other_notebooks_alone(
    colab: FakeColab, provider: ColabProvider, runtimes: FakeRuntimes
) -> None:
    colab.configure(sessions=[NOTEBOOK])
    runtimes.pending = 2
    start(provider)
    assert provider.status().state is SessionState.READY
    assert provider.account().machine is MachineState.RUNNING
    provider.stop()
    assert colab.state["sessions"] == [NOTEBOOK]
    assert colab.state["log"][0] == "create L4"


def test_a_shortage_leaves_nothing_behind(
    colab: FakeColab, provider: ColabProvider, runtimes: FakeRuntimes, tmp_path: Path
) -> None:
    runtimes.outcome = SHORTAGE
    with pytest.raises(GpuUnavailableError, match="no A100 for this account"):
        start(provider, Gpu.A100)
    assert not has_record(tmp_path)
    assert runtimes.calls == ["POST runtimes", "GET operations"]
    assert colab.state["log"] == []


def test_an_unknown_failure_is_checked_by_name(
    provider: ColabProvider, runtimes: FakeRuntimes, tmp_path: Path
) -> None:
    runtimes.outcome = {"error": {"code": 13, "message": "internal"}}
    with pytest.raises(ComputeError, match="could not create the VM: internal"):
        start(provider)
    assert runtimes.calls[-1] == "GET runtimes"
    assert not has_record(tmp_path)


@pytest.mark.parametrize("status", [403, 429, 400])
def test_a_refused_request_needs_no_cleanup(
    provider: ColabProvider, runtimes: FakeRuntimes, tmp_path: Path, status: int
) -> None:
    runtimes.failures = {"POST runtimes": status}
    with pytest.raises(ComputeError):
        start(provider)
    assert runtimes.calls == ["POST runtimes"]
    assert not has_record(tmp_path)


def test_a_vm_whose_creation_was_never_confirmed_is_released(
    colab: FakeColab, provider: ColabProvider, runtimes: FakeRuntimes, tmp_path: Path
) -> None:
    runtimes.is_cut = True
    with pytest.raises(ComputeError, match="Could not reach"):
        start(provider)
    assert colab.state["sessions"] == []
    assert not has_record(tmp_path)


def leave_a_record(tmp_path: Path, operation: str | None, age: float = 0) -> SessionRecord:
    """What a studio that died while Colab was creating its VM leaves behind."""
    record = SessionRecord(
        name="studio-dead",
        gpu=Gpu.L4,
        started_at=time.time() - age,
        is_named=True,
        operation=operation,
        units_per_hour=2,
    )
    state = tmp_path / "state"
    state.mkdir()
    (state / "colab-session.json").write_text(record.model_dump_json())
    return record


SPEC = {"accelerator": "L4"}


@pytest.mark.parametrize("status", [None, 404, 500])
def test_a_vm_is_released_after_a_crash_whatever_became_of_its_operation(
    colab: FakeColab,
    provider: ColabProvider,
    runtimes: FakeRuntimes,
    tmp_path: Path,
    status: int | None,
) -> None:
    colab.configure(sessions=[NOTEBOOK])
    runtimes._create(leave_a_record(tmp_path, "operations/1").name, SPEC)
    runtimes.failures = {"GET operations": status} if status else {}
    provider.stop()
    assert colab.state["sessions"] == [NOTEBOOK]
    assert not has_record(tmp_path)


def test_a_vm_that_appears_after_a_cut_request_is_not_forgotten(
    colab: FakeColab,
    provider: ColabProvider,
    runtimes: FakeRuntimes,
    tmp_path: Path,
) -> None:
    runtimes.is_cut = runtimes.is_late = True
    with pytest.raises(StopNotConfirmedError, match="may still create"):
        start(provider)
    assert provider.account().machine is MachineState.UNCONFIRMED

    runtimes.deliver()
    provider.stop()
    assert colab.state["sessions"] == []
    assert not has_record(tmp_path)


def test_a_cut_request_is_settled_in_the_end(provider: ColabProvider, tmp_path: Path) -> None:
    leave_a_record(tmp_path, None, age=700)
    provider.stop()
    assert not has_record(tmp_path)


def test_a_record_of_the_api_never_stops_a_notebook_without_the_api(
    colab: FakeColab, tmp_path: Path
) -> None:
    colab.configure(sessions=[NOTEBOOK])
    leave_a_record(tmp_path, "operations/1")
    provider = make_provider(colab, tmp_path / "state")
    assert provider.account().machine is MachineState.UNCONFIRMED
    with pytest.raises(StopNotConfirmedError, match="cannot check"):
        provider.stop()
    assert colab.state["sessions"] == [NOTEBOOK]
    assert has_record(tmp_path)


def test_an_unconfirmed_stop_is_not_awaited_twice(
    provider: ColabProvider, runtimes: FakeRuntimes, tmp_path: Path
) -> None:
    leave_a_record(tmp_path, "operations/1")
    runtimes.failures = {"GET operations": 500, "GET runtimes": 500}
    with pytest.raises(StopNotConfirmedError):
        provider.stop()
    runtimes.calls.clear()
    with pytest.raises(StopNotConfirmedError):
        provider.stop()
    assert runtimes.calls.count("GET runtimes") == 1


def test_a_cleanup_never_asks_to_sign_in(
    colab: FakeColab, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_module, "_get_token_from_keyring", lambda: None)
    monkeypatch.setattr(api_module, "LEGACY_TOKEN_PATH", str(tmp_path / "missing"))
    leave_a_record(tmp_path, "operations/1")
    provider = ColabProvider(
        tmp_path / "state",
        cli=ColabCli(str(colab.home / "colab")),
        find_api=lambda: RuntimeApi("my-project"),
        sleep=lambda _: None,
    )
    with pytest.raises(StopNotConfirmedError):
        provider.stop()
    assert has_record(tmp_path)


def test_a_vm_that_cannot_be_deleted_is_reported(
    colab: FakeColab, provider: ColabProvider, runtimes: FakeRuntimes, tmp_path: Path
) -> None:
    runtimes.is_cut = True
    runtimes.failures = {"DELETE runtimes": 500}
    with pytest.raises(StopNotConfirmedError):
        start(provider)
    assert has_record(tmp_path)


def test_a_vm_whose_kernel_never_answers_is_released(
    colab: FakeColab, provider: ColabProvider
) -> None:
    colab.configure(broken_kernel=True)
    with pytest.raises(ComputeError, match="watchdog did not start"):
        start(provider)
    assert colab.state["sessions"] == []


def test_enabling_waits_until_the_api_answers(runtimes: FakeRuntimes) -> None:
    runtimes.unanswered = 2
    RuntimeApi("my-project", lambda: runtimes, sleep=lambda _: None).enable()
    assert runtimes.calls == ["POST services", *["GET subscription"] * 3]


def test_a_project_the_account_cannot_change_is_explained(runtimes: FakeRuntimes) -> None:
    runtimes.failures = {"POST services": 403}
    with pytest.raises(ComputeError, match="did not let the studio enable") as caught:
        RuntimeApi("my-project", lambda: runtimes).enable()
    assert "console.cloud.google.com" in caught.value.hint


def test_the_api_is_only_used_once_a_project_is_saved(tmp_path: Path) -> None:
    assert load_api(tmp_path) is None
    save_project(tmp_path, "my-project")
    assert load_api(tmp_path) is not None
