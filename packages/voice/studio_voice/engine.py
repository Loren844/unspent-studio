"""What the pipeline expects from a narration engine."""

from pathlib import Path
from typing import Protocol

from studio_core.schema import Language, VoiceConfig


class VoiceEngine(Protocol):
    def synthesize(self, text: str, language: Language, voice: VoiceConfig, output: Path) -> None:
        """Write the narration of `text` to `output` as a WAV file."""
        ...

    def close(self) -> None:
        """Free the model's memory."""
        ...
