import json
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from studio_core.compute.base import Gpu
from studio_core.compute.fake import Faults
from studio_core.errors import ApprovalError, NotReadyError
from studio_core.schema import AssetState
from studio_pipeline import production as production_module
from studio_pipeline.jobs import JobKind, JobState
from studio_pipeline.production import Production, ProductionState
from studio_pipeline.quotes import Approval, RenderKind
from studio_pipeline.studio import Studio
from studio_testing import add_project, fake

type MakeStudio = Callable[..., Studio]


@pytest.fixture(autouse=True)
def short_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(production_module, "RETRY_SECONDS", 0.05)
    monkeypatch.setattr(production_module, "_POLL_SECONDS", 0.02)


def approve(studio: Studio, project_id: str, max_units: float = 50) -> Approval:
    quote = studio.quote_video(project_id)
    return Approval(quote.id, quote.clips_gpu, max_units)


def outcome(studio: Studio, project_id: str) -> Production:
    studio.finish()
    production = studio.production(project_id)
    assert production is not None
    return production


@pytest.mark.media
def test_one_approval_makes_the_whole_video(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=2)
    quote = studio.quote_video(project_id)
    assert (quote.pictures, quote.clips) == (2, 2)
    studio.start_video(project_id, approve(studio, project_id))
    final = outcome(studio, project_id)
    assert final.state is ProductionState.DONE, final.error
    assert final.units_used > 0
    assert studio.store.load(project_id).project.export.state is AssetState.DONE
    assert [job.kind for job in reversed(studio.jobs(project_id))] == list(JobKind)
    with pytest.raises(NotReadyError, match="already finished"):
        studio.quote_video(project_id)


def test_the_limit_covers_both_machines_together(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=2)
    provider = fake(studio)
    estimate = provider.estimate

    def dearer_clips(tasks, gpu):  # type: ignore[no-untyped-def]
        """The narration turned out longer than the text suggested."""
        found = estimate(tasks, gpu)
        is_clip = hasattr(tasks[0], "keyframe") and tasks[0].keyframe != Path()
        return found if not is_clip else type(found)(gpu, 60, 40, 40, measured=False)

    provider.estimate = dearer_clips  # type: ignore[method-assign]
    studio.start_video(project_id, approve(studio, project_id, max_units=2))
    final = outcome(studio, project_id)
    assert final.state is ProductionState.FAILED
    assert "of the 2 approved are left" in (final.error or "")
    assert [job.kind for job in studio.jobs(project_id)] == [JobKind.KEYFRAMES, JobKind.VOICE]


def test_a_missing_gpu_is_waited_for_a_limited_number_of_times(make_studio: MakeStudio) -> None:
    studio = make_studio(Faults(unavailable_gpus=frozenset(Gpu)))
    project_id = add_project(studio, scenes=1)
    studio.start_video(project_id, approve(studio, project_id))
    final = outcome(studio, project_id)
    assert final.state is ProductionState.FAILED
    renders = [job for job in studio.jobs(project_id) if job.kind is JobKind.KEYFRAMES]
    assert len(renders) == production_module.GPU_ATTEMPTS


def test_nothing_else_starts_while_it_waits_for_a_gpu(
    make_studio: MakeStudio, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(production_module, "RETRY_SECONDS", 60)
    studio = make_studio(Faults(unavailable_gpus=frozenset(Gpu)))
    project_id = add_project(studio, scenes=1)
    studio.start_video(project_id, approve(studio, project_id))
    deadline = time.monotonic() + 30
    while (found := studio.production(project_id)) is None or found.next_try_at is None:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert found.state is ProductionState.RUNNING
    quote = studio.quote(project_id, RenderKind.KEYFRAMES)
    # From this process, or from the page of another one.
    for other in (studio, make_studio()):
        with pytest.raises(NotReadyError, match="in the background"):
            other.start_render(project_id, RenderKind.KEYFRAMES, Approval(quote.id, quote.gpu, 5))
    studio.cancel_everything(project_id)
    final = outcome(studio, project_id)
    assert (final.state, final.next_try_at) == (ProductionState.CANCELLED, None)


def test_a_lost_machine_is_replaced_once(make_studio: MakeStudio) -> None:
    studio = make_studio(Faults(disconnect_after=1))
    project_id = add_project(studio, scenes=3)
    studio.start_video(project_id, approve(studio, project_id))
    deadline = time.monotonic() + 30
    while studio.store.load(project_id).project.scenes[-1].image.state is not AssetState.DONE:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    studio.cancel_everything(project_id)
    studio.finish()
    states = [job.state for job in studio.jobs(project_id) if job.kind is JobKind.KEYFRAMES]
    assert states == [JobState.DONE, JobState.FAILED]


def test_cancelling_stops_the_job_and_everything_after_it(make_studio: MakeStudio) -> None:
    studio = make_studio(task_seconds=60)
    project_id = add_project(studio, scenes=1)
    studio.start_video(project_id, approve(studio, project_id))
    with pytest.raises(NotReadyError, match="already"):
        studio.start_video(project_id, approve(studio, project_id))
    while not any(job.session for job in studio.jobs(project_id)):
        time.sleep(0.01)
    # As another process would.
    assert make_studio().cancel_everything(project_id)
    assert outcome(studio, project_id).state is ProductionState.CANCELLED
    assert studio.jobs(project_id)[0].state is JobState.CANCELLED
    assert not studio.is_busy(project_id)
    assert not studio.cancel_everything(project_id)


def test_nothing_starts_without_a_matching_approval(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=2)
    approval = approve(studio, project_id)
    for wrong in (
        Approval("other", approval.gpu, 50),
        Approval(approval.quote_id, approval.gpu, 0.01),
        Approval(approval.quote_id, approval.gpu, float("nan")),
    ):
        with pytest.raises(ApprovalError):
            studio.start_video(project_id, wrong)
    assert studio.jobs(project_id) == []
    assert studio.production(project_id) is None


def test_a_dead_process_leaves_an_interrupted_video(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=1)
    folder = studio.store.folder(project_id) / "production"
    folder.mkdir()
    (folder / "latest.json").write_text(Production(max_units=2).model_dump_json())
    found = studio.production(project_id)
    assert found is not None
    assert found.state is ProductionState.INTERRUPTED


def test_a_job_written_by_a_newer_version_is_still_read(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=1)
    job = studio.start_voice(project_id)
    studio.finish()
    path = studio.store.folder(project_id) / "jobs" / f"{job.id}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "from_the_future": 7.4}))
    assert [found.id for found in studio.jobs(project_id)] == [job.id]
