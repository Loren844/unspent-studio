"""Burned-in captions, written as an ASS subtitle file."""

from collections.abc import Sequence
from dataclasses import dataclass

from studio_core.schema import CaptionStyle, VideoFormat

from studio_assembler.timing import Word

_SENTENCE_END = (".", "!", "?", "\u2026", "\u0964")
_CLAUSE_END = (",", ";", ":")
_LONGEST_PAUSE_SECONDS = 0.6


@dataclass(frozen=True, slots=True)
class _Look:
    font: str
    size: int
    outline: float
    shadow: float
    max_words: int
    max_characters: int
    uppercase: bool


_LOOKS = {
    CaptionStyle.POP: _Look(
        font="Poppins ExtraBold",
        size=128,
        outline=8,
        shadow=0,
        max_words=3,
        max_characters=16,
        uppercase=True,
    ),
    CaptionStyle.CLEAN: _Look(
        font="Poppins SemiBold",
        size=86,
        outline=3,
        shadow=2,
        max_words=6,
        max_characters=24,
        uppercase=False,
    ),
}
# ASS colors are written &HAABBGGRR.
_WHITE = "&H00FFFFFF"
_ACTIVE = "&H0040E0FF"
_INK = "&H00101010"
_DIMMED = r"{\alpha&H70&}"
_BOTTOM_MARGIN = 560
"""Keeps text above the buttons and description that short-video apps draw over the frame."""
_SIDE_MARGIN = 110


def split_lines(words: Sequence[Word], *, max_words: int, max_characters: int) -> list[list[Word]]:
    """Group words into short captions that respect punctuation and pauses."""
    lines: list[list[Word]] = []
    line: list[Word] = []
    for word in words:
        if line:
            length = sum(len(item.text) + 1 for item in line) + len(word.text)
            paused = word.start - line[-1].end > _LONGEST_PAUSE_SECONDS
            if len(line) >= max_words or length > max_characters or paused:
                lines.append(line)
                line = []
        line.append(word)
        ends_clause = word.text.endswith(_CLAUSE_END) and len(line) > 1
        if word.text.endswith(_SENTENCE_END) or ends_clause:
            lines.append(line)
            line = []
    if line:
        lines.append(line)
    return lines


def render_ass(words: Sequence[Word], style: CaptionStyle, video: VideoFormat) -> str:
    """Build the subtitle file. The word being spoken is highlighted."""
    look = _LOOKS[style]
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {video.width}
PlayResY: {video.height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, BorderStyle, Outline, \
Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{look.font},{look.size},{_WHITE},{_INK},{_INK},1,{look.outline},{look.shadow},2,\
{_SIDE_MARGIN},{_SIDE_MARGIN},{_BOTTOM_MARGIN},1

[Events]
Format: Layer, Start, End, Style, Text
"""
    lines = split_lines(words, max_words=look.max_words, max_characters=look.max_characters)
    events: list[str] = []
    for index, line in enumerate(lines):
        next_start = lines[index + 1][0].start if index + 1 < len(lines) else line[-1].end + 0.3
        for position, word in enumerate(line):
            is_last = position == len(line) - 1
            end = min(next_start, word.end + 0.3) if is_last else line[position + 1].start
            if end <= word.start:
                continue
            text = " ".join(
                _word(item, look, style, active=other == position, spoken=other <= position)
                for other, item in enumerate(line)
            )
            events.append(f"Dialogue: 0,{_timestamp(word.start)},{_timestamp(end)},Caption,{text}")
    return header + "\n".join(events) + "\n"


def _word(word: Word, look: _Look, style: CaptionStyle, *, active: bool, spoken: bool) -> str:
    text = _escape(word.text.upper() if look.uppercase else word.text)
    if style is CaptionStyle.POP:
        return rf"{{\1c{_ACTIVE}\fscx108\fscy108}}{text}{{\r}}" if active else text
    return text if spoken else f"{_DIMMED}{text}{{\\r}}"


def _escape(text: str) -> str:
    """ASS has no escape for braces and backslashes, so use look-alikes."""
    return text.replace("\\", "\u2216").replace("{", "(").replace("}", ")")


def _timestamp(seconds: float) -> str:
    centiseconds = round(seconds * 100)
    minutes, rest = divmod(centiseconds, 6000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest // 100:02d}.{rest % 100:02d}"
