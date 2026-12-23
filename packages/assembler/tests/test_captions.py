import itertools
import re
from pathlib import Path

import pytest
from studio_assembler.captions import render_ass, split_lines
from studio_assembler.timing import Word, align, time_words
from studio_core.schema import CaptionStyle, Language, VideoFormat


def heard(*items: tuple[str, float, float]) -> list[Word]:
    return [Word(*item) for item in items]


def test_script_words_take_the_timing_of_the_words_heard() -> None:
    timed = align("Hello, world!", heard(("hello", 0.1, 0.4), ("world", 0.5, 0.9)), 1.0)
    assert timed == heard(("Hello,", 0.1, 0.4), ("world!", 0.5, 0.9))


def test_a_misheard_word_keeps_the_script_spelling() -> None:
    timed = align(
        "The Kokoro voice", heard(("the", 0, 0.2), ("cocoro", 0.2, 0.7), ("voice", 0.7, 1)), 1.0
    )
    assert [word.text for word in timed] == ["The", "Kokoro", "voice"]
    assert timed[1].start == 0.2


def test_missing_words_share_the_gap_between_their_neighbors() -> None:
    timed = align("one two three four", heard(("one", 0, 0.5), ("four", 1.5, 2)), 2.0)
    assert timed[1].start == 0.5
    assert timed[2].end == pytest.approx(1.5)
    assert timed[1].end == timed[2].start


def test_timing_never_goes_backwards_or_past_the_recording() -> None:
    messy = heard(("a", 0.5, 0.9), ("b", 0.4, 0.6), ("c", 0.8, 9.0))
    timed = align("a b c", messy, 2.0)
    marks = [mark for word in timed for mark in (word.start, word.end)]
    assert marks == sorted(marks)
    assert marks[-1] <= 2.0


def test_silence_falls_back_to_even_pacing() -> None:
    timed = time_words("three short words", Path("x.wav"), Language.ENGLISH, 3.0, lambda *_: [])
    assert timed[0].start == 0
    assert timed[-1].end == pytest.approx(3.0)


def test_lines_break_at_punctuation_pauses_and_width() -> None:
    words = heard(
        ("Stop.", 0, 0.3),
        ("Look", 0.3, 0.5),
        ("again", 1.5, 1.8),
        ("extraordinarily", 1.8, 2.5),
    )
    lines = split_lines(words, max_words=3, max_characters=16)
    assert [[word.text for word in line] for line in lines] == [
        ["Stop."],
        ["Look"],
        ["again"],
        ["extraordinarily"],
    ]


@pytest.mark.parametrize("style", [CaptionStyle.POP, CaptionStyle.CLEAN])
def test_exactly_one_caption_is_visible_at_a_time(style: CaptionStyle) -> None:
    words = align("The tide goes out, and a whole city appears.", [], 4.0)
    events = re.findall(r"Dialogue: 0,(\S+?),(\S+?),", render_ass(words, style, VideoFormat()))
    assert len(events) == len(words)
    for (_, end), (start, _) in itertools.pairwise(events):
        assert end <= start


def test_script_text_cannot_inject_formatting() -> None:
    ass = render_ass(heard((r"{\fs900}boom", 0, 1)), CaptionStyle.CLEAN, VideoFormat())
    assert r"{\fs900}" not in ass
