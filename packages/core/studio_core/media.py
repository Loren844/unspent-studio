"""Thin wrappers around FFmpeg and ffprobe."""

import json
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from studio_core.errors import MissingToolError, StudioError


@dataclass(frozen=True, slots=True)
class MediaInfo:
    seconds: float
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None


def _run(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    if shutil.which(command[0]) is None:
        raise MissingToolError(
            f"{command[0]} is not installed.", hint="Install FFmpeg and make sure it is on PATH."
        )
    # A new session keeps Ctrl+C with the studio, which stops the batch in order.
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )


def ffmpeg(arguments: Sequence[str]) -> str:
    """Run FFmpeg and return its log, which filters such as loudnorm report through."""
    result = _run(["ffmpeg", "-hide_banner", "-nostats", "-y", *arguments])
    if result.returncode != 0:
        detail = result.stderr.strip().splitlines()[-1:] or ["no output"]
        raise StudioError(f"FFmpeg failed: {detail[0]}")
    return result.stderr


def ffmpeg_filters() -> set[str]:
    """Names of the filters this FFmpeg build was compiled with."""
    listing = _run(["ffmpeg", "-hide_banner", "-filters"]).stdout
    # Lines look like " .. ass   V->V   Render ASS subtitles...", after a legend.
    return set(re.findall(r"^ \S+ (\w+) +\S+->\S+", listing, re.MULTILINE))


def probe(path: Path) -> MediaInfo:
    result = _run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]
    )
    if result.returncode != 0:
        raise StudioError(f"{path.name} is not a readable media file.")
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    info = MediaInfo(
        seconds=float(data["format"].get("duration", 0.0)),
        audio_codec=audio["codec_name"] if audio else None,
    )
    if video is None:
        return info
    numerator, denominator = (int(part) for part in video["r_frame_rate"].split("/"))
    return MediaInfo(
        seconds=info.seconds,
        width=video["width"],
        height=video["height"],
        fps=numerator / denominator if denominator else None,
        video_codec=video["codec_name"],
        audio_codec=info.audio_codec,
    )
