from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from studio_core.compute.fake import FakeProvider, Faults
from studio_core.schema import VoiceEngineId
from studio_pipeline.settings import ProviderId, Settings
from studio_pipeline.studio import Studio
from studio_testing import ToneVoice, hears_nothing

type MakeStudio = Callable[..., Studio]


@pytest.fixture
def voice() -> ToneVoice:
    return ToneVoice()


@pytest.fixture
def make_studio(tmp_path: Path, voice: ToneVoice) -> Iterator[MakeStudio]:
    studios: list[Studio] = []

    def make(faults: Faults | None = None, *, task_seconds: float = 0.0) -> Studio:
        studio = Studio(
            Settings(home=tmp_path, state=tmp_path / "state", provider=ProviderId.SIMULATED),
            FakeProvider(faults=faults, task_seconds=task_seconds),
            {VoiceEngineId.KOKORO: voice},
            transcriber=hears_nothing,
            poll_seconds=0.01,
        )
        studios.append(studio)
        return studio

    yield make
    for studio in studios:
        studio.close()
