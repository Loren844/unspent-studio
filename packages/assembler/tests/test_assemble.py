import re
from pathlib import Path

import pytest
from studio_assembler.assemble import DISCLOSURE, TARGET_LUFS, SceneMedia, assemble
from studio_core.media import ffmpeg, probe
from studio_core.schema import CaptionStyle, Music, VideoFormat

pytestmark = pytest.mark.media


@pytest.fixture
def scenes(tmp_path: Path) -> list[SceneMedia]:
    media = []
    for index, seconds in enumerate((1.21, 1.47)):
        clip, narration = tmp_path / f"{index}.mp4", tmp_path / f"{index}.wav"
        source = "testsrc2=s=480x832:r=16:d=1"
        ffmpeg(["-f", "lavfi", "-i", source, "-metadata", "title=private", str(clip)])
        tone = f"sine=f=300:d={seconds - 0.3},volume=0.05"
        ffmpeg(["-f", "lavfi", "-i", tone, str(narration)])
        media.append(SceneMedia(clip, narration, seconds, stretch=seconds, words=[]))
    return media


def loudness(path: Path) -> float:
    log = ffmpeg(["-i", str(path), "-af", "ebur128", "-f", "null", "-"])
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1])


def test_quiet_audio_is_raised_to_the_platform_level(
    scenes: list[SceneMedia], tmp_path: Path
) -> None:
    output = tmp_path / "it's: a short.mp4"
    assemble(
        scenes,
        output,
        video=VideoFormat(),
        captions=CaptionStyle.OFF,
        music=None,
        music_file=None,
        progress=lambda *_: None,
    )
    assert probe(output).seconds == pytest.approx(1.21 + 1.47, abs=0.05)
    assert loudness(output) == pytest.approx(TARGET_LUFS, abs=1.0)
    content = output.read_bytes()
    assert b"private" not in content
    assert DISCLOSURE.encode() in content


def test_short_music_is_looped_to_the_end(scenes: list[SceneMedia], tmp_path: Path) -> None:
    track, output = tmp_path / "track.wav", tmp_path / "short.mp4"
    ffmpeg(["-f", "lavfi", "-i", "sine=f=900:d=0.5", str(track)])
    seen: list[float] = []
    assemble(
        scenes,
        output,
        video=VideoFormat(),
        captions=CaptionStyle.CLEAN,
        music=Music(path="music/track.wav"),
        music_file=track,
        progress=lambda value, _: seen.append(value),
    )
    assert probe(output).seconds == pytest.approx(1.21 + 1.47, abs=0.05)
    assert seen == sorted(seen)
    assert seen[-1] == 1.0
