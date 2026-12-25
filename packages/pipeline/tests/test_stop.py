"""Nothing may leave a machine running unnoticed, nor hang the program that started it."""

import os
import signal
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from studio_core.compute.base import SessionStatus, StopNotConfirmedError
from studio_core.compute.fake import FakeProvider
from studio_core.schema import SceneDraft
from studio_pipeline.jobs import JobFiles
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
