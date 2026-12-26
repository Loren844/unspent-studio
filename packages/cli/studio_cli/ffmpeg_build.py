"""An FFmpeg of the studio's own, for machines that have none or one without captions."""

import os
import platform
import shutil
import sys
import zipfile
from pathlib import Path

from studio_core.errors import MissingToolError, StudioError
from studio_core.media import ffmpeg, ffmpeg_filters
from studio_voice.download import cache_dir, fetch

_SOURCE = (
    "https://media.githubusercontent.com/media/zackees/ffmpeg_bins/"
    "df95abcb0ce6efff710dda5ef28a2f6f1dc21493/v8.0"
)
_ARM = frozenset({"arm64", "aarch64"})
_CHECKSUMS = {
    "linux": "ca75b05e887c7a97676632f673031875847be83daa9794298fed9cef8cac14ad",
    "linux_arm64": "e03efe471c03b999f10988d5db62ae3bd94837463291b3c7755528b100e97d6f",
    "darwin": "70fd5b21cb37b6ea97c8b584cf76b3cc6a90179831c9c269811b9716c28605fb",
    "darwin_arm64": "b2da44a8169c4d09a97db996250690c3346f72e4795521d23d3dbb1e72421207",
}


def find_problem() -> str | None:
    """Why the FFmpeg on PATH cannot be used, or None when it can."""
    try:
        ffmpeg(["-f", "lavfi", "-i", "nullsrc=d=0.1", "-c:v", "libx264", "-f", "null", "-"])
        filters = ffmpeg_filters()
    except StudioError as error:
        return error.message
    if shutil.which("ffprobe") is None:
        return "ffprobe is not on PATH."
    return None if "ass" in filters else "This build cannot draw captions."


def use_own_build() -> None:
    """Prefer the downloaded build. It only exists when the machine's own was not enough."""
    folder = _folder()
    paths = os.environ.get("PATH", "").split(os.pathsep)
    if (folder / "ffprobe").is_file() and str(folder) not in paths:
        os.environ["PATH"] = os.pathsep.join([str(folder), *paths])


def install() -> None:
    """Download a build and use it. Nothing changes outside the cache folder."""
    name = _platform()
    archive = fetch(f"{_SOURCE}/{name}.zip", _CHECKSUMS[name], _folder() / f"{name}.zip")
    try:
        _extract(archive, name)
        archive.unlink()
    except OSError as error:
        raise StudioError(
            f"Could not install FFmpeg: {error}.", hint=f"It needs 400 MB in {_folder()}."
        ) from error
    use_own_build()


def _extract(archive: Path, name: str) -> None:
    with zipfile.ZipFile(archive) as content:
        # `use_own_build` looks for ffprobe, so an interrupted extraction is started again.
        for program in ("ffmpeg", "ffprobe"):
            partial = _folder() / f"{program}.part"
            with content.open(f"{name}/{program}") as source, partial.open("wb") as target:
                shutil.copyfileobj(source, target)
            partial.chmod(0o755)
            partial.replace(_folder() / program)


def _folder() -> Path:
    return cache_dir() / "ffmpeg"


def _platform() -> str:
    name = f"{sys.platform}_arm64" if platform.machine().lower() in _ARM else sys.platform
    if name not in _CHECKSUMS:
        raise MissingToolError(
            "FFmpeg is not installed.", hint="Install FFmpeg and make sure it is on PATH."
        )
    return name
