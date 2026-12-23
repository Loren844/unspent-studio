"""Word timings for captions.

The recording is transcribed only to learn *when* words are spoken. The words shown on screen
always come from the script, so a transcription mistake never reaches the video.
"""

import functools
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Protocol

from faster_whisper import WhisperModel
from studio_core.schema import Language

WHISPER_MODEL = "base"

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    start: float
    end: float


class Transcriber(Protocol):
    def __call__(self, recording: Path, language: Language) -> list[Word]: ...


@functools.cache
def _whisper() -> WhisperModel:
    return WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")


def transcribe(recording: Path, language: Language) -> list[Word]:
    segments, _ = _whisper().transcribe(
        str(recording), language=language.value, word_timestamps=True, beam_size=1
    )
    return [
        Word(word.word.strip(), float(word.start), float(word.end))
        for segment in segments
        for word in segment.words or []
    ]


def _normalize(word: str) -> str:
    return "".join(character for character in word.casefold() if character.isalnum())


def align(script: str, heard: Sequence[Word], seconds: float) -> list[Word]:
    """Give every word of `script` a time span, using `heard` as evidence.

    Words found in both are anchors. The rest share the gap between their neighbors in
    proportion to their length, which stays unnoticeable because gaps are short.
    """
    words = script.split()
    spans: list[tuple[float, float] | None] = [None] * len(words)
    matcher = SequenceMatcher(
        a=[_normalize(word) for word in words],
        b=[_normalize(word.text) for word in heard],
        autojunk=False,
    )
    for tag, a_start, a_end, b_start, b_end in matcher.get_opcodes():
        # A one-to-one replacement is a spelling difference ("7" and "seven"), so it is an anchor.
        if tag == "equal" or (tag == "replace" and a_end - a_start == b_end - b_start):
            for offset in range(a_end - a_start):
                source = heard[b_start + offset]
                spans[a_start + offset] = (source.start, source.end)

    timed: list[Word] = []
    cursor = 0.0
    index = 0
    while index < len(words):
        span = spans[index]
        if span is not None:
            start = min(max(span[0], cursor), seconds)
            cursor = min(max(span[1], start), seconds)
            timed.append(Word(words[index], start, cursor))
            index += 1
            continue
        gap_end = index
        while gap_end < len(words) and spans[gap_end] is None:
            gap_end += 1
        following = spans[gap_end] if gap_end < len(words) else None
        limit = max(cursor, following[0]) if following else seconds
        timed += _spread(words[index:gap_end], cursor, limit)
        cursor = limit
        index = gap_end
    return timed


def _spread(words: Sequence[str], start: float, end: float) -> list[Word]:
    total = sum(len(word) + 1 for word in words)
    timed: list[Word] = []
    cursor = start
    for word in words:
        stop = cursor + (end - start) * (len(word) + 1) / total
        timed.append(Word(word, cursor, stop))
        cursor = stop
    return timed


def time_words(
    script: str,
    recording: Path,
    language: Language,
    seconds: float,
    transcriber: Transcriber = transcribe,
) -> list[Word]:
    """Time the words of `script`, falling back to even pacing when nothing is recognized."""
    heard = transcriber(recording, language)
    if not heard:
        logger.warning("No speech recognized in %s; captions use estimated timing", recording.name)
    return align(script, heard, seconds)
