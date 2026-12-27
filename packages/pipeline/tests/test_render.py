import errno
import math
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from studio_core.compute.base import Gpu, NothingToStopError, StopNotConfirmedError
from studio_core.compute.fake import FakeProvider, Faults
from studio_core.errors import ApprovalError, ConflictError, NotReadyError
from studio_core.fingerprints import image_fingerprint
from studio_core.media import ffmpeg
from studio_core.schema import (
    AssetState,
    ImageAsset,
    Language,
    Project,
    ProjectSettings,
    Review,
    SceneDraft,
)
from studio_pipeline.jobs import Job, JobFiles, JobState
from studio_pipeline.quotes import Approval, RenderKind
from studio_pipeline.results import Result, attach
from studio_pipeline.studio import Studio
from studio_testing import (
    ToneVoice,
    add_project,
    approve_all,
    fake,
    finish,
    ready_for_videos,
    render,
    seen,
)

type MakeStudio = Callable[..., Studio]

pytestmark = pytest.mark.media

KEYFRAMES, VIDEOS = RenderKind.KEYFRAMES, RenderKind.VIDEOS


def test_a_batch_cut_at_scene_six_resumes_at_scene_six(make_studio: MakeStudio) -> None:
    studio = make_studio(Faults(disconnect_after=5))
    project_id = add_project(studio, scenes=8)
    broken = finish(studio, render(studio, project_id, KEYFRAMES))
    assert broken.state is JobState.FAILED
    assert "stopped answering" in (broken.error or "")
    assert broken.session is not None
    assert broken.session.stopped
    states = [s.image.state for s in studio.store.load(project_id).project.scenes]
    assert states == [AssetState.DONE] * 5 + [AssetState.PENDING] * 3

    fake(studio).faults.disconnect_after = None
    fake(studio).submitted.clear()
    resumed = finish(studio, render(studio, project_id, KEYFRAMES))
    assert resumed.state is JobState.DONE
    assert [task.scene_id for task in fake(studio).submitted] == ["s6", "s7", "s8"]


def test_one_failure_is_retried_within_the_batch(make_studio: MakeStudio) -> None:
    studio = make_studio(Faults(failures=Counter({"s2": 1})))
    project_id = add_project(studio)
    assert finish(studio, render(studio, project_id, KEYFRAMES)).state is JobState.DONE
    scenes = studio.store.load(project_id).project.scenes
    assert [scene.image.attempts for scene in scenes] == [1, 2, 1]


def test_a_scene_that_keeps_failing_does_not_stop_the_others(make_studio: MakeStudio) -> None:
    studio = make_studio(Faults(failures=Counter({"s1": 9})))
    project_id = add_project(studio)
    job = finish(studio, render(studio, project_id, KEYFRAMES))
    assert job.state is JobState.FAILED
    assert "1 of 3 scenes failed" in (job.error or "")
    scenes = studio.store.load(project_id).project.scenes
    assert [s.image.state for s in scenes] == [AssetState.FAILED, AssetState.DONE, AssetState.DONE]
    assert scenes[0].image.error == "Simulated failure."


def test_the_machine_is_stopped_after_every_outcome(make_studio: MakeStudio) -> None:
    for faults in (None, Faults(disconnect_after=1), Faults(failures=Counter({"s1": 9}))):
        studio = make_studio(faults)
        finish(studio, render(studio, add_project(studio), KEYFRAMES))
        assert fake(studio).stop_calls == 1
        assert studio.account().active_sessions == ()


def test_cancelling_stops_the_machine_and_keeps_finished_files(make_studio: MakeStudio) -> None:
    studio = make_studio(task_seconds=0.4)
    project_id = add_project(studio)
    job = render(studio, project_id, KEYFRAMES)
    while studio.job(project_id, job.id).completed < 1:
        time.sleep(0.02)
    studio.cancel(project_id, job.id)
    cancelled = finish(studio, job)
    assert cancelled.state is JobState.CANCELLED
    assert fake(studio).stop_calls == 1
    states = [s.image.state for s in studio.store.load(project_id).project.scenes]
    assert states[0] is AssetState.DONE
    assert states[2] is AssetState.PENDING


def test_an_unavailable_a100_falls_back_to_an_l4(make_studio: MakeStudio) -> None:
    studio = make_studio(Faults(unavailable_gpus=frozenset({Gpu.A100})))
    project_id = ready_for_videos(studio, scenes=1)
    job = finish(studio, render(studio, project_id, VIDEOS))
    assert job.state is JobState.DONE
    assert job.session is not None
    assert job.session.gpu is Gpu.L4
    assert job.session.expected_minutes is not None


def test_a_machine_is_announced_before_it_is_ready(
    make_studio: MakeStudio, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=1)
    begin = studio.provider.start
    rates: list[float] = []

    def start(*arguments: Any, **options: Any) -> None:
        *_, progress = arguments
        begin(*arguments, **options)
        progress("Setting up the machine")
        [job] = studio.jobs(project_id)
        assert job.session is not None
        rates.append(job.session.units_per_hour)

    monkeypatch.setattr(studio.provider, "start", start)
    assert finish(studio, render(studio, project_id, KEYFRAMES)).state is JobState.DONE
    [rate] = rates
    assert rate > 0


def test_a_session_refused_before_it_started_stops_nothing(
    make_studio: MakeStudio, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=1)
    stops = []

    def refuse(*_: object, **__: object) -> None:
        raise NothingToStopError("An earlier request may still create a VM.")

    monkeypatch.setattr(studio.provider, "start", refuse)
    monkeypatch.setattr(studio.provider, "stop", lambda: stops.append(1))
    job = finish(studio, render(studio, project_id, KEYFRAMES))
    assert job.state is JobState.FAILED
    assert "earlier request" in (job.error or "")
    assert job.session is None
    assert studio.close() == []
    assert stops == []


def test_fallback_can_be_refused(make_studio: MakeStudio) -> None:
    studio = make_studio(Faults(unavailable_gpus=frozenset({Gpu.A100})))
    project_id = ready_for_videos(studio, scenes=1)
    quote = studio.quote(project_id, VIDEOS)
    approval = Approval(quote.id, quote.gpu, quote.suggested_max_units, allow_fallback=False)
    job = finish(studio, studio.start_render(project_id, VIDEOS, approval))
    assert "No A100 is available" in (job.error or "")


def test_reaching_the_unit_limit_stops_the_batch(
    make_studio: MakeStudio, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=8)
    quote = studio.quote(project_id, KEYFRAMES)
    # The machine turns out to be far more expensive than estimated.
    monkeypatch.setattr("studio_core.compute.fake._UNITS_PER_HOUR", {Gpu.L4: 60.0})
    approval = Approval(quote.id, quote.gpu, max_units=quote.suggested_max_units)
    with pytest.raises(ApprovalError, match="below the estimate"):
        studio.start_render(project_id, KEYFRAMES, approval)
    monkeypatch.setattr(studio.provider, "estimate", lambda tasks, gpu: quote.estimate)
    job = finish(studio, studio.start_render(project_id, KEYFRAMES, approval))
    assert "limit of 1 units was reached" in (job.error or "")
    assert 0 < job.completed < 8
    assert fake(studio).stop_calls == 1


def test_an_approval_is_void_once_the_storyboard_changes(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio)
    quote = studio.quote(project_id, KEYFRAMES)
    loaded = studio.store.load(project_id)
    drafts = [SceneDraft(narration="Other", image_prompt="Other")]
    studio.edit(project_id, loaded.etag, scenes=drafts)
    with pytest.raises(ApprovalError, match="Nothing was started"):
        studio.start_render(project_id, KEYFRAMES, Approval(quote.id, quote.gpu, 100))
    assert fake(studio).submitted == []


def test_videos_need_an_approved_keyframe(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio)
    finish(studio, studio.start_voice(project_id))
    finish(studio, render(studio, project_id, KEYFRAMES))
    with pytest.raises(NotReadyError, match="not approved yet: scene 1, 2, 3"):
        studio.quote(project_id, VIDEOS)
    studio.review_keyframes(project_id, seen(studio, project_id, "s2"), Review.APPROVED)
    assert studio.quote(project_id, VIDEOS).scene_ids == ("s2",)


def test_an_edit_made_during_a_render_wins(make_studio: MakeStudio) -> None:
    studio = make_studio(task_seconds=0.3)
    project_id = add_project(studio, scenes=1)
    job = render(studio, project_id, KEYFRAMES)
    while not fake(studio).submitted:
        time.sleep(0.01)
    loaded = studio.store.load(project_id)
    draft = SceneDraft(id="s1", narration="This is line number 1.", image_prompt="New idea")
    studio.edit(project_id, loaded.etag, scenes=[draft])
    finish(studio, job)
    [scene] = studio.store.load(project_id).project.scenes
    assert scene.image_prompt == "New idea"
    assert scene.image.state is AssetState.PENDING


def test_only_one_job_runs_per_project(make_studio: MakeStudio) -> None:
    studio = make_studio(task_seconds=0.3)
    project_id = add_project(studio)
    job = render(studio, project_id, KEYFRAMES)
    with pytest.raises(NotReadyError, match="already running"):
        studio.start_voice(project_id)
    studio.cancel(project_id, job.id)
    finish(studio, job)


def test_a_job_left_by_a_dead_process_is_closed_and_its_machine_stopped(
    make_studio: MakeStudio,
) -> None:
    studio = make_studio()
    project_id = add_project(studio)
    job = finish(studio, render(studio, project_id, KEYFRAMES))
    assert job.session is not None
    files = JobFiles(studio.store.folder(project_id))
    session = job.session.model_copy(update={"stopped": False})
    files.save(job.model_copy(update={"state": JobState.RUNNING, "session": session}))
    studio.store.update(
        project_id, lambda p: setattr(p.scenes[0].video, "state", AssetState.RUNNING)
    )

    successor = make_studio()
    recovered = successor.job(project_id, job.id)

    assert recovered.state is JobState.INTERRUPTED
    assert recovered.session is not None
    assert recovered.session.stopped
    assert fake(successor).stop_calls == 1
    scene = successor.store.load(project_id).project.scenes[0]
    assert scene.video.state is AssetState.PENDING


def test_a_running_job_is_visible_to_other_processes(make_studio: MakeStudio) -> None:
    owner, observer = make_studio(task_seconds=0.5), make_studio()
    project_id = add_project(owner)
    job = render(owner, project_id, KEYFRAMES)
    assert observer.job(project_id, job.id).state is JobState.RUNNING
    observer.cancel(project_id, job.id)
    assert finish(owner, job).state is JobState.CANCELLED


def test_closing_the_studio_releases_the_machine(make_studio: MakeStudio) -> None:
    studio = make_studio(task_seconds=5)
    project_id = add_project(studio)
    job = render(studio, project_id, KEYFRAMES)
    closer = threading.Thread(target=studio.close)
    closer.start()
    closer.join(timeout=5)
    assert not closer.is_alive()
    assert studio.job(project_id, job.id).state is JobState.CANCELLED
    assert studio.account().active_sessions == ()


def test_a_narration_fix_reuses_the_clip_when_its_length_holds(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = ready_for_videos(studio, scenes=1)
    finish(studio, render(studio, project_id, VIDEOS))
    loaded = studio.store.load(project_id)
    clip = loaded.project.scenes[0].video.path
    fixed = SceneDraft(id="s1", narration="This was line number 1.", image_prompt="Pool 1")
    studio.edit(project_id, loaded.etag, scenes=[fixed])
    finish(studio, studio.start_voice(project_id))
    scene = studio.store.load(project_id).project.scenes[0]
    assert scene.video.state is AssetState.DONE
    assert scene.video.path == clip


def test_a_much_longer_narration_needs_a_new_clip(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = ready_for_videos(studio, scenes=1)
    finish(studio, render(studio, project_id, VIDEOS))
    loaded = studio.store.load(project_id)
    longer = "This is line number one and it now goes on for longer."
    draft = SceneDraft(id="s1", narration=longer, image_prompt="Pool 1")
    studio.edit(project_id, loaded.etag, scenes=[draft])
    finish(studio, studio.start_voice(project_id))
    scene = studio.store.load(project_id).project.scenes[0]
    assert scene.image.review is Review.APPROVED
    assert scene.video.state is AssetState.PENDING


def test_approving_all_then_rejecting_one(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = ready_for_videos(studio)
    approve_all(studio, project_id)
    studio.review_keyframes(project_id, seen(studio, project_id, "s2"), Review.REJECTED)
    assert studio.quote(project_id, KEYFRAMES).scene_ids == ("s2",)
    assert studio.quote(project_id, VIDEOS).scene_ids == ("s1", "s3")


def test_a_full_disk_does_not_keep_the_machine_running(
    make_studio: MakeStudio, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    project_id = add_project(studio)
    save = JobFiles.save

    def save_until_full(files: JobFiles, job: Job) -> None:
        if job.completed or job.message == "Stopping the machine":
            raise OSError(errno.ENOSPC, "No space left on device")
        save(files, job)

    monkeypatch.setattr(JobFiles, "save", save_until_full)
    monkeypatch.setattr(threading, "excepthook", lambda _: None)
    job = render(studio, project_id, KEYFRAMES)
    assert studio.wait(job, timeout=30)
    assert fake(studio).stop_calls == 1
    assert studio.account().active_sessions == ()


def test_a_job_that_cannot_clean_up_still_ends(
    make_studio: MakeStudio, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    project_id = add_project(studio)

    def fail(_: Job) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(studio, "_release_assets", fail)
        assert finish(studio, render(studio, project_id, KEYFRAMES)).state is JobState.DONE
    assert finish(studio, studio.start_voice(project_id)).state is JobState.DONE


def test_a_decision_only_counts_for_the_keyframe_that_was_seen(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=1)
    finish(studio, render(studio, project_id, KEYFRAMES))
    on_screen = seen(studio, project_id)
    studio.review_keyframes(project_id, on_screen, Review.REJECTED)
    finish(studio, render(studio, project_id, KEYFRAMES))
    with pytest.raises(ConflictError, match="No decision was recorded"):
        studio.review_keyframes(project_id, on_screen, Review.APPROVED)
    [scene] = studio.store.load(project_id).project.scenes
    assert scene.image.review is Review.PENDING


def test_a_keyframe_rejected_during_the_batch_is_not_rendered(make_studio: MakeStudio) -> None:
    studio = make_studio(task_seconds=0.4)
    project_id = ready_for_videos(studio)
    fake(studio).submitted.clear()
    job = render(studio, project_id, VIDEOS)
    while not fake(studio).submitted:
        time.sleep(0.01)
    studio.review_keyframes(project_id, seen(studio, project_id, "s3"), Review.REJECTED)
    done = finish(studio, job)
    assert [task.scene_id for task in fake(studio).submitted] == ["s1", "s2"]
    assert done.state is JobState.DONE
    assert "Skipped 1" in done.message


@pytest.mark.parametrize("limit", [math.inf, math.nan, -1.0, 0.0])
def test_a_limit_must_be_a_limit(make_studio: MakeStudio, limit: float) -> None:
    studio = make_studio()
    project_id = add_project(studio)
    quote = studio.quote(project_id, KEYFRAMES)
    for approval in (
        Approval(quote.id, quote.gpu, max_units=limit),
        Approval(quote.id, quote.gpu, max_units=50, max_minutes=limit),
    ):
        with pytest.raises(ApprovalError, match="positive numbers"):
            studio.start_render(project_id, KEYFRAMES, approval)


def test_a_typo_in_the_project_file_does_not_end_the_batch(make_studio: MakeStudio) -> None:
    studio = make_studio(task_seconds=0.3)
    project_id = add_project(studio)
    path = studio.store.folder(project_id) / "project.json"
    job = render(studio, project_id, KEYFRAMES)
    while not fake(studio).submitted:
        time.sleep(0.01)
    good = path.read_text()
    path.write_text(good.replace('"revision"', "revision", 1))
    while "Waiting for you" not in studio.job(project_id, job.id).message:
        time.sleep(0.01)
    path.write_text(good)
    assert finish(studio, job).state is JobState.DONE
    states = {scene.image.state for scene in studio.store.load(project_id).project.scenes}
    assert states == {AssetState.DONE}


def test_a_paid_file_that_was_never_recorded_is_found_again(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio)
    finish(studio, render(studio, project_id, KEYFRAMES))
    # The state a crash leaves between saving the file and updating the project.
    studio.store.update(project_id, lambda p: setattr(p.scenes[1], "image", ImageAsset()))
    with pytest.raises(NotReadyError, match="already rendered"):
        studio.quote(project_id, KEYFRAMES)
    image = studio.store.load(project_id).project.scenes[1].image
    assert image.state is AssetState.DONE
    assert image.review is Review.PENDING


def test_a_stop_that_cannot_be_confirmed_stays_visible(
    make_studio: MakeStudio, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    project_id = add_project(studio)
    job = finish(studio, render(studio, project_id, KEYFRAMES))
    assert job.session is not None
    session = job.session.model_copy(update={"stopped": False})
    JobFiles(studio.store.folder(project_id)).save(
        job.model_copy(update={"state": JobState.RUNNING, "session": session})
    )

    def fail() -> None:
        raise StopNotConfirmedError("Could not confirm.")

    successor = make_studio()
    monkeypatch.setattr(successor.provider, "stop", fail)
    [recovered] = successor.jobs(project_id)
    assert recovered.state is JobState.INTERRUPTED
    assert recovered.error == "Could not confirm."
    assert recovered.session is not None
    assert not recovered.session.stopped


def test_replacing_the_music_outdates_the_export(make_studio: MakeStudio, tmp_path: Path) -> None:
    studio = make_studio()
    project_id = ready_for_videos(studio, scenes=1)
    finish(studio, render(studio, project_id, VIDEOS))
    track = tmp_path / "track.wav"
    for frequency in (300, 600):
        ffmpeg(["-f", "lavfi", "-i", f"sine=f={frequency}:d=1", str(track)])
        studio.set_music(project_id, track)
        assert studio.store.load(project_id).project.export.state is AssetState.PENDING
        finish(studio, studio.start_assembly(project_id))
        assert studio.store.load(project_id).project.export.state is AssetState.DONE


def test_the_voice_model_is_unloaded_before_encoding(
    make_studio: MakeStudio, voice: ToneVoice, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    project_id = ready_for_videos(studio, scenes=1)
    finish(studio, render(studio, project_id, VIDEOS))
    assert voice.loaded
    loaded_while_encoding: list[bool] = []

    def encode(*_: object) -> str:
        loaded_while_encoding.append(voice.loaded)
        return "Done"

    monkeypatch.setattr("studio_pipeline.studio.assemble_short", encode)
    finish(studio, studio.start_assembly(project_id))
    assert loaded_while_encoding == [False]


def test_a_simulated_picture_never_becomes_a_paid_clip(
    make_studio: MakeStudio, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_id = ready_for_videos(make_studio(), scenes=2)

    monkeypatch.setattr(FakeProvider, "simulated", False)
    real = make_studio()
    with pytest.raises(NotReadyError, match="not approved yet: scene 1, 2"):
        real.quote(project_id, VIDEOS)
    # The placeholder files are still on disk, and must not be taken for finished renders.
    assert real.quote(project_id, KEYFRAMES).scene_ids == ("s1", "s2")
    assert finish(real, render(real, project_id, KEYFRAMES)).state is JobState.DONE
    image = real.store.load(project_id).project.scenes[0].image
    assert not image.simulated
    assert image.review is Review.PENDING


def test_a_placeholder_never_replaces_a_real_file(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio, scenes=1)
    loaded = studio.store.load(project_id)
    fingerprint = image_fingerprint(loaded.project, loaded.project.scenes[0])
    real = Result("s1", is_image=True, fingerprint=fingerprint, media_seconds=0)
    placeholder = replace(real, simulated=True)
    for result in (real, placeholder):
        (loaded.root / result.path).parent.mkdir(parents=True, exist_ok=True)
        (loaded.root / result.path).touch()

        def record(project: Project, result: Result = result) -> None:
            attach(project, loaded.root, result)

        studio.store.update(project_id, record)

    assert studio.store.load(project_id).project.scenes[0].image.path == real.path
    assert (loaded.root / real.path).is_file()


def test_a_new_language_and_speed_pick_a_voice_of_that_language(make_studio: MakeStudio) -> None:
    studio = make_studio()
    project_id = add_project(studio)
    loaded = studio.store.load(project_id)
    settings = ProjectSettings(
        language=Language.FRENCH, voice=studio.adjust_voice(loaded.project.voice, None, 1.2)
    )
    voice = studio.edit(project_id, loaded.etag, settings=settings).project.voice
    assert (voice.voice, voice.speed) == ("ff-siwis", 1.2)
