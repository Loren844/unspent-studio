from pathlib import Path

import pytest
from studio_core.errors import ApprovalError, NotFoundError, StudioError
from studio_core.media import ffmpeg, probe
from studio_core.schema import Language
from studio_voice.library import VoiceLibrary

pytestmark = pytest.mark.media


@pytest.fixture
def recording(tmp_path: Path) -> Path:
    path = tmp_path / "recording.m4a"
    ffmpeg(["-f", "lavfi", "-i", "sine=d=5", str(path)])
    return path


def add(library: VoiceLibrary, recording: Path, *, consent: bool = True) -> str:
    return library.add(
        recording, name="My voice", language=Language.ENGLISH, transcript="Hi.", consent=consent
    ).id


def test_cloning_without_consent_stores_nothing(tmp_path: Path, recording: Path) -> None:
    library = VoiceLibrary(tmp_path / "voices")
    with pytest.raises(ApprovalError, match="explicit permission"):
        add(library, recording, consent=False)
    assert not (tmp_path / "voices").exists()


def test_a_voice_records_the_consent_given(tmp_path: Path, recording: Path) -> None:
    library = VoiceLibrary(tmp_path / "voices")
    voice_id = add(library, recording)
    assert "permission" in library.get(voice_id).consent
    assert probe(library.sample(voice_id)).audio_codec == "pcm_s16le"
    with pytest.raises(StudioError, match="already in your voices"):
        add(library, recording)
    library.remove(voice_id)
    assert library.list() == []


def test_a_replaced_voice_gets_another_id(tmp_path: Path, recording: Path) -> None:
    library = VoiceLibrary(tmp_path / "voices")
    first = add(library, recording)
    library.remove(first)
    ffmpeg(["-f", "lavfi", "-i", "sine=f=500:d=4", str(recording)])
    second = add(library, recording)
    assert first.startswith("my-voice-")
    assert second.startswith("my-voice-")
    assert first != second


def test_a_sample_that_is_too_short_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "short.wav"
    ffmpeg(["-f", "lavfi", "-i", "sine=d=1", str(path)])
    with pytest.raises(StudioError, match="between 3 and 30"):
        add(VoiceLibrary(tmp_path / "voices"), path)


def test_unknown_voices_are_reported(tmp_path: Path) -> None:
    with pytest.raises(NotFoundError):
        VoiceLibrary(tmp_path).get("../secret")
