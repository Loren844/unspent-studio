from pathlib import Path

import pytest
from studio_core.errors import NotFoundError
from studio_core.media import probe
from studio_core.presets import PRESETS
from studio_core.schema import Language, VoiceConfig
from studio_voice.catalog import VOICES, voices_for
from studio_voice.kokoro import KokoroEngine


def test_every_language_and_preset_has_a_voice() -> None:
    assert all(voices_for(language) for language in Language)
    english = {voice.id for voice in voices_for(Language.ENGLISH)}
    assert all(preset.voice in english for preset in PRESETS.values())


def test_a_voice_from_another_language_is_refused(tmp_path: Path) -> None:
    with pytest.raises(NotFoundError, match="ff-siwis"):
        KokoroEngine().synthesize(
            "Bonjour", Language.FRENCH, VoiceConfig(voice="af-heart"), tmp_path / "out.wav"
        )


@pytest.mark.models
@pytest.mark.parametrize("language", list(Language))
def test_kokoro_speaks_every_language(tmp_path: Path, language: Language) -> None:
    voice = next(voice for voice in VOICES if voice.language is language)
    output = tmp_path / "out.wav"
    text = "\u0928\u092e\u0938\u094d\u0924\u0947" if language is Language.HINDI else "Taxi, radio."
    KokoroEngine().synthesize(text, language, VoiceConfig(voice=voice.id), output)
    assert 0.3 < probe(output).seconds < 6
