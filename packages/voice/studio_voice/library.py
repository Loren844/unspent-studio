"""The user's own cloned voices, stored next to the projects and never uploaded."""

import hashlib
import re
import shutil
import tempfile
from pathlib import Path
from typing import Annotated

from pydantic import AwareDatetime, Field, StringConstraints
from studio_core.errors import ApprovalError, NotFoundError, StudioError
from studio_core.media import ffmpeg, probe
from studio_core.schema import Language, Model, Slug, utc_now
from studio_core.store import slugify, write_atomic

CONSENT_STATEMENT = (
    "This is my own voice, or I have the explicit permission of the person speaking to clone it."
)
MIN_SAMPLE_SECONDS = 3.0
MAX_SAMPLE_SECONDS = 30.0


class ClonedVoice(Model):
    id: Slug
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    language: Language
    transcript: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    """What is said in the sample. The model needs it to separate voice from words."""
    consent: str
    created_at: AwareDatetime = Field(default_factory=utc_now)


class VoiceLibrary:
    def __init__(self, root: Path) -> None:
        self.root = root

    def list(self) -> list[ClonedVoice]:
        return [
            ClonedVoice.model_validate_json(path.read_bytes())
            for path in sorted(self.root.glob("*/voice.json"))
        ]

    def get(self, voice_id: str) -> ClonedVoice:
        path = self._folder(voice_id) / "voice.json"
        if not path.is_file():
            raise NotFoundError(f"There is no cloned voice named '{voice_id}'.")
        return ClonedVoice.model_validate_json(path.read_bytes())

    def sample(self, voice_id: str) -> Path:
        return self._folder(voice_id) / "sample.wav"

    def add(
        self, recording: Path, *, name: str, language: Language, transcript: str, consent: bool
    ) -> ClonedVoice:
        if not consent:
            raise ApprovalError(
                "A voice cannot be cloned without consent.",
                hint=f'Confirm this statement: "{CONSENT_STATEMENT}"',
            )
        seconds = probe(recording).seconds
        if not MIN_SAMPLE_SECONDS <= seconds <= MAX_SAMPLE_SECONDS:
            raise StudioError(
                f"The sample lasts {seconds:.1f} s.",
                hint=f"Record between {MIN_SAMPLE_SECONDS:.0f} and {MAX_SAMPLE_SECONDS:.0f} s.",
            )
        # The id identifies what the voice is made of, so replacing it outdates old narration.
        digest = hashlib.sha256(transcript.encode() + recording.read_bytes()).hexdigest()[:6]
        voice_id = f"{slugify(name)}-{digest}"
        if self._folder(voice_id).exists():
            raise StudioError("This recording is already in your voices.")
        voice = ClonedVoice(
            id=voice_id,
            name=name,
            language=language,
            transcript=transcript,
            consent=CONSENT_STATEMENT,
        )
        folder = self._folder(voice.id)
        with tempfile.TemporaryDirectory(prefix="studio-") as work:
            sample = Path(work) / "sample.wav"
            ffmpeg(
                [
                    *("-i", str(recording), "-vn", "-ac", "1", "-ar", "24000"),
                    *("-af", "loudnorm=I=-20:TP=-2", "-ar", "24000", "-map_metadata", "-1"),
                    str(sample),
                ]
            )
            folder.mkdir(parents=True)
            shutil.move(sample, folder / "sample.wav")
        write_atomic(folder / "voice.json", voice.model_dump_json(indent=2).encode())
        return voice

    def remove(self, voice_id: str) -> None:
        self.get(voice_id)
        shutil.rmtree(self._folder(voice_id))

    def _folder(self, voice_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", voice_id):
            raise NotFoundError(f"There is no cloned voice named '{voice_id}'.")
        return self.root / voice_id
