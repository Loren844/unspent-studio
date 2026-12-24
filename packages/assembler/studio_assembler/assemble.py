"""Turns clips, narration and music into one vertical MP4."""

import json
import re
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from studio_core.errors import StudioError
from studio_core.media import ffmpeg
from studio_core.schema import CaptionStyle, Music, VideoFormat

from studio_assembler.captions import render_ass
from studio_assembler.timing import Word

FONTS = Path(__file__).parent / "fonts"
TARGET_LUFS = -14.0
"""The level TikTok, Reels and Shorts normalize to."""
TRUE_PEAK_DB = -1.5
DISCLOSURE = "AI-generated video, made with Unspent Studio."
"""Replaces the clips' own metadata, which contains prompts and node settings."""
_SAMPLE_RATE = 48_000
_VOICE_COMPRESSOR = "acompressor=threshold=-26dB:ratio=3:attack=5:release=120"
"""Evens out speech peaks, which would otherwise keep the mix below the target level."""


@dataclass(frozen=True, slots=True)
class SceneMedia:
    clip: Path
    narration: Path
    seconds: float
    stretch: float
    words: Sequence[Word]


def assemble(
    scenes: Sequence[SceneMedia],
    output: Path,
    *,
    video: VideoFormat,
    captions: CaptionStyle,
    music: Music | None,
    music_file: Path | None,
    progress: Callable[[float, str], None],
) -> None:
    """Write the finished short to `output`."""
    boundaries = _frame_boundaries([scene.seconds for scene in scenes], video.fps)
    with tempfile.TemporaryDirectory(prefix="studio-") as name:
        work = Path(name)
        segments: list[Path] = []
        for index, scene in enumerate(scenes):
            progress(0.6 * index / len(scenes), f"Fitting scene {index + 1} of {len(scenes)}")
            segment = work / f"{index:03d}.mp4"
            _fit_clip(scene, segment, boundaries[index + 1] - boundaries[index], video)
            segments.append(segment)

        progress(0.6, "Mixing audio")
        starts = [frame / video.fps for frame in boundaries]
        audio = work / "mix.wav"
        gain_db = music.gain_db if music else 0.0
        _mix_audio(scenes, starts, audio, music_file=music_file, gain_db=gain_db)
        normalized = work / "audio.wav"
        _normalize_loudness(audio, normalized)

        progress(0.75, "Adding captions and encoding")
        captions_file: Path | None = None
        if captions is not CaptionStyle.OFF:
            words = [
                Word(word.text, word.start + start, word.end + start)
                for scene, start in zip(scenes, starts, strict=False)
                for word in scene.words
            ]
            captions_file = work / "captions.ass"
            captions_file.write_text(render_ass(words, captions, video), encoding="utf-8")
        _encode(segments, normalized, captions_file, output, work)
    progress(1.0, "Done")


def _frame_boundaries(seconds: Sequence[float], fps: int) -> list[int]:
    """Cut points in whole frames, rounded cumulatively so sound never drifts from picture."""
    boundaries = [0]
    total = 0.0
    for value in seconds:
        total += value
        boundaries.append(round(total * fps))
    return boundaries


def _fit_clip(scene: SceneMedia, output: Path, frames: int, video: VideoFormat) -> None:
    size = f"{video.width}:{video.height}"
    filters = ",".join(
        [
            f"setpts={scene.stretch:.6f}*(PTS-STARTPTS)",
            f"scale={size}:force_original_aspect_ratio=increase:flags=lanczos",
            f"crop={size}",
            f"fps={video.fps}",
            # Rounding can leave the clip a few frames short: hold the last one.
            "tpad=stop_mode=clone:stop_duration=1",
            "setsar=1",
            "format=yuv420p",
        ]
    )
    ffmpeg(
        [
            *("-i", str(scene.clip), "-vf", filters, "-frames:v", str(frames), "-an"),
            *("-c:v", "libx264", "-preset", "veryfast", "-crf", "14", str(output)),
        ]
    )


def _mix_audio(
    scenes: Sequence[SceneMedia],
    starts: Sequence[float],
    output: Path,
    *,
    music_file: Path | None,
    gain_db: float,
) -> None:
    total = starts[len(scenes)]
    inputs: list[str] = []
    graph: list[str] = []
    stereo = f"aresample={_SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo"
    for index, scene in enumerate(scenes):
        inputs += ["-i", str(scene.narration)]
        length = starts[index + 1] - starts[index]
        graph.append(
            f"[{index}:a]{stereo},{_VOICE_COMPRESSOR},apad=whole_dur={length:.6f},atrim=0:{length:.6f}[v{index}]"
        )
    labels = "".join(f"[v{index}]" for index in range(len(scenes)))
    graph.append(f"{labels}concat=n={len(scenes)}:v=0:a=1[voice]")
    result = "[voice]"
    if music_file is not None:
        inputs += ["-stream_loop", "-1", "-i", str(music_file)]
        fade_start = max(0.0, total - 1.5)
        graph += [
            "[voice]asplit[main][key]",
            f"[{len(scenes)}:a]{stereo},atrim=0:{total:.6f},volume={gain_db}dB,"
            f"afade=t=out:st={fade_start:.3f}:d=1.5[bed]",
            "[bed][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[ducked]",
            "[main][ducked]amix=inputs=2:duration=first:normalize=0[mixed]",
        ]
        result = "[mixed]"
    ffmpeg([*inputs, "-filter_complex", ";".join(graph), "-map", result, str(output)])


def _normalize_loudness(source: Path, output: Path) -> None:
    """Two passes: measure first, so the correction is right from the first word."""
    target = f"loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK_DB}:LRA=11"
    log = ffmpeg(["-i", str(source), "-af", f"{target}:print_format=json", "-f", "null", "-"])
    report = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", log)
    if report is None:
        raise StudioError("FFmpeg did not report the loudness of the mix.")
    measured = json.loads(report.group())
    if measured["input_i"] == "-inf":  # Silence has no loudness to correct.
        ffmpeg(["-i", str(source), str(output)])
        return
    applied = (
        f"{target}:linear=true:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
        f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
        f":offset={measured['target_offset']}"
    )
    ffmpeg(["-i", str(source), "-af", applied, "-ar", str(_SAMPLE_RATE), str(output)])


def _encode(
    segments: Sequence[Path], audio: Path, captions: Path | None, output: Path, work: Path
) -> None:
    playlist = work / "segments.txt"
    playlist.write_text("".join(f"file '{path.name}'\n" for path in segments), encoding="utf-8")
    filters = []
    if captions is not None:
        filters = ["-vf", f"ass=filename={_quote(captions)}:fontsdir={_quote(FONTS)}"]
    temporary = output.with_name(f".{output.stem}.partial.mp4")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        ffmpeg(
            [
                *("-f", "concat", "-safe", "0", "-i", str(playlist), "-i", str(audio)),
                *("-map", "0:v", "-map", "1:a", *filters),
                *("-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high"),
                *("-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k"),
                *("-map_metadata", "-1", "-metadata", f"comment={DISCLOSURE}"),
                *("-fflags", "+bitexact", "-flags:v", "+bitexact"),
                *("-shortest", "-movflags", "+faststart", str(temporary)),
            ]
        )
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


def _quote(path: Path) -> str:
    """Escape a path for use inside an FFmpeg filter argument."""
    escaped = str(path).replace("\\", "\\\\").replace("'", "'\\\\\\''").replace(":", "\\:")
    return f"'{escaped}'"
