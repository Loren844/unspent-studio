"""Builds a studio from the environment."""

from studio_colab.api import load_api
from studio_colab.provider import ColabProvider
from studio_core.compute.base import ComputeProvider
from studio_core.compute.fake import FakeProvider
from studio_core.schema import VoiceEngineId
from studio_voice.clone import CloneEngine
from studio_voice.kokoro import KokoroEngine
from studio_voice.library import VoiceLibrary

from studio_pipeline.local_steps import VoiceEngines
from studio_pipeline.settings import ProviderId, Settings
from studio_pipeline.studio import Studio

SIMULATED_TASK_SECONDS = 1.5
"""Slow enough for progress to be visible in the demo."""


def build_provider(settings: Settings) -> ComputeProvider:
    if settings.provider is ProviderId.SIMULATED:
        return FakeProvider(task_seconds=SIMULATED_TASK_SECONDS)
    return ColabProvider(settings.state, find_api=lambda: load_api(settings.state))


def build_studio(settings: Settings | None = None) -> Studio:
    settings = settings or Settings.from_environment()
    engines: VoiceEngines = {
        VoiceEngineId.KOKORO: KokoroEngine(),
        VoiceEngineId.CLONE: CloneEngine(VoiceLibrary(settings.voices)),
    }
    return Studio(settings, build_provider(settings), engines)
