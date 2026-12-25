"""Nothing may leave a machine running unnoticed, nor hang the program that started it."""

import os
import signal
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from studio_core.compute.base import SessionStatus, StopNotConfirmedError
from studio_core.compute.fake import FakeProvider
from studio_core.schema import SceneDraft
from studio_pipeline.jobs import Job, JobFiles, JobState
from studio_pipeline.quotes import Approval, RenderKind
from studio_pipeline.settings import ProviderId, Settings
from studio_pipeline.studio import Studio


class SlowStop(FakeProvider):
    """Takes a moment to stop, and can fail to."""

    def __init__(self, *, fails: bool) -> None:
        super().__init__()
        self.fails = fails

    def stop(self) -> SessionStatus:
        time.sleep(0.5)
        if self.fails:
            raise StopNotConfirmedError("Still listed.")
        return super().stop()


@pytest.mark.parametrize(("fails", "problems"), [(False, []), (True, ["Still listed."])])
def test_an_interrupted_stop_still_ends_and_reports(
    tmp_path: Path, fails: bool, problems: list[str]
) -> None:
    provider = SlowStop(fails=fails)
    settings = Settings(tmp_path, tmp_path / "state", ProviderId.SIMULATED)
    studio = Studio(settings, provider, {})
    threading.Timer(0.1, os.kill, [os.getpid(), signal.SIGINT]).start()
    with pytest.raises(KeyboardInterrupt):
        studio.stop_compute()
    assert provider.stop_calls == 0

    assert studio.close() == problems
    assert provider.stop_calls == (0 if fails else 1)


def test_a_failed_stop_asked_from_the_page_is_reported_at_the_exit(tmp_path: Path) -> None:
    settings = Settings(tmp_path, tmp_path / "state", ProviderId.SIMULATED)
    studio = Studio(settings, SlowStop(fails=True), {})
    with ThreadPoolExecutor() as requests:
        request = requests.submit(studio.stop_compute)
        time.sleep(0.1)
        assert studio.close() == ["Still listed."]
        assert isinstance(request.exception(), StopNotConfirmedError)


def test_a_job_whose_end_could_not_be_saved_does_not_block_the_project(
    make_studio: Callable[..., Studio], monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    created = studio.create_project("Full disk")
    scenes = [SceneDraft(narration="A line.", image_prompt="A pool")]
    studio.edit(created.project.id, created.etag, scenes=scenes)
    quote = studio.quote(created.project.id, RenderKind.KEYFRAMES)
    save = JobFiles.save

    def fail_at_the_end(files: JobFiles, job: Job) -> None:
        if job.state is not JobState.RUNNING and job.state is not JobState.INTERRUPTED:
            raise OSError("No space left on device")
        save(files, job)

    monkeypatch.setattr(JobFiles, "save", fail_at_the_end)
    monkeypatch.setattr(threading, "excepthook", lambda _: None)
    approval = Approval(quote_id=quote.id, gpu=quote.gpu, max_units=5)
    job = studio.start_render(created.project.id, RenderKind.KEYFRAMES, approval)
    assert studio.wait(job, timeout=30)

    closed = studio.job(created.project.id, job.id)
    assert closed.state is JobState.INTERRUPTED
    assert closed.session
    assert closed.session.stopped


def test_a_job_that_cannot_start_does_not_block_the_exit(
    make_studio: Callable[..., Studio], monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    created = studio.create_project("Full disk")
    scenes = [SceneDraft(narration="A line.", image_prompt="A pool")]
    studio.edit(created.project.id, created.etag, scenes=scenes)
    quote = studio.quote(created.project.id, RenderKind.KEYFRAMES)

    def fail(*_: object) -> None:
        raise OSError("No space left on device")

    monkeypatch.setattr(JobFiles, "save", fail)
    approval = Approval(quote_id=quote.id, gpu=quote.gpu, max_units=5)
    with pytest.raises(OSError, match="No space left"):
        studio.start_render(created.project.id, RenderKind.KEYFRAMES, approval)

    closing = threading.Thread(target=studio.close, daemon=True)
    closing.start()
    closing.join(timeout=5)
    assert not closing.is_alive()
