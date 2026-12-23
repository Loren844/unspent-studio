"""Built-in Kokoro voices offered for each language."""

from dataclasses import dataclass

from studio_core.schema import Language


@dataclass(frozen=True, slots=True)
class BuiltInVoice:
    id: str
    name: str
    language: Language
    description: str


VOICES: tuple[BuiltInVoice, ...] = (
    BuiltInVoice("af-heart", "Heart", Language.ENGLISH, "US, female, warm"),
    BuiltInVoice("af-bella", "Bella", Language.ENGLISH, "US, female, lively"),
    BuiltInVoice("af-sarah", "Sarah", Language.ENGLISH, "US, female, casual"),
    BuiltInVoice("af-nicole", "Nicole", Language.ENGLISH, "US, female, whispered"),
    BuiltInVoice("am-michael", "Michael", Language.ENGLISH, "US, male, narrator"),
    BuiltInVoice("am-onyx", "Onyx", Language.ENGLISH, "US, male, deep"),
    BuiltInVoice("am-puck", "Puck", Language.ENGLISH, "US, male, energetic"),
    BuiltInVoice("bf-emma", "Emma", Language.ENGLISH, "UK, female, composed"),
    BuiltInVoice("bm-george", "George", Language.ENGLISH, "UK, male, storyteller"),
    BuiltInVoice("ef-dora", "Dora", Language.SPANISH, "Female"),
    BuiltInVoice("em-alex", "Alex", Language.SPANISH, "Male"),
    BuiltInVoice("ff-siwis", "Siwis", Language.FRENCH, "Female"),
    BuiltInVoice("hf-alpha", "Alpha", Language.HINDI, "Female"),
    BuiltInVoice("hm-omega", "Omega", Language.HINDI, "Male"),
    BuiltInVoice("if-sara", "Sara", Language.ITALIAN, "Female"),
    BuiltInVoice("im-nicola", "Nicola", Language.ITALIAN, "Male"),
    BuiltInVoice("pf-dora", "Dora", Language.PORTUGUESE, "Brazil, female"),
    BuiltInVoice("pm-alex", "Alex", Language.PORTUGUESE, "Brazil, male"),
)


def voices_for(language: Language) -> list[BuiltInVoice]:
    return [voice for voice in VOICES if voice.language is language]
