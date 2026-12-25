"""`unspent doctor`: what is missing on this machine, and how to fix it."""

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from studio_colab.api import load_api
from studio_colab.cli import find_colab
from studio_core.errors import StudioError
from studio_core.media import ffmpeg, ffmpeg_filters
from studio_pipeline.studio import Studio

_NEEDED_DISK_GB = 2


class Status(StrEnum):
    OK = "ok"
    OPTIONAL = "optional"
    """Missing, but only one feature depends on it."""
    MISSING = "missing"


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: Status
    detail: str
    fix: str = ""


def run_checks(studio: Studio) -> list[Check]:
    checks: tuple[Callable[[Studio], Check], ...] = (
        _check_ffmpeg,
        _check_disk,
        _check_ssh,
        _check_account,
        _check_api,
        _check_uv,
    )
    return [check(studio) for check in checks]


def _check_ffmpeg(_: Studio) -> Check:
    name = "FFmpeg"
    install = "Install a full FFmpeg build, with libx264 and libass."
    try:
        ffmpeg(["-f", "lavfi", "-i", "nullsrc=d=0.1", "-c:v", "libx264", "-f", "null", "-"])
        filters = ffmpeg_filters()
    except StudioError as error:
        return Check(name, Status.MISSING, error.message, install)
    if shutil.which("ffprobe") is None:
        return Check(name, Status.MISSING, "ffprobe is not on PATH.", install)
    if "ass" not in filters:
        return Check(name, Status.MISSING, "This build cannot draw captions.", install)
    return Check(name, Status.OK, "encodes H.264 and draws captions")


def _check_disk(studio: Studio) -> Check:
    name = "Disk space"
    folder = studio.settings.home
    folder.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(folder).free / 1e9
    if free < _NEEDED_DISK_GB:
        return Check(name, Status.MISSING, f"{free:.1f} GB free", f"Free {_NEEDED_DISK_GB} GB.")
    return Check(name, Status.OK, f"{free:.0f} GB free")


def _check_ssh(_: Studio) -> Check:
    if shutil.which("ssh") is None:
        return Check(
            "OpenSSH", Status.MISSING, "`ssh` is not on PATH.", "Install the OpenSSH client."
        )
    return Check("OpenSSH", Status.OK, "carries the private tunnel to Colab")


def _check_account(studio: Studio) -> Check:
    name = "Colab account"
    if studio.provider.simulated:
        return Check(name, Status.OK, "not needed by the simulated provider")
    try:
        find_colab()
    except StudioError as error:
        return Check(name, Status.MISSING, error.message, error.hint)
    account = studio.account()
    if not account.connected:
        return Check(name, Status.MISSING, account.problem or "not connected")
    if not account.balance:
        return Check(
            name,
            Status.MISSING,
            "no compute units left",
            "Rendering needs a paid Colab balance. The free tier does not allow it.",
        )
    running = f", running: {', '.join(account.active_sessions)}" if account.active_sessions else ""
    return Check(name, Status.OK, f"{account.balance:g} units{running}")


def _check_api(studio: Studio) -> Check:
    name = "Colab API"
    if studio.provider.simulated:
        return Check(name, Status.OK, "not needed by the simulated provider")
    if load_api(studio.settings.state) is None:
        return Check(
            name,
            Status.OPTIONAL,
            "not connected, so GPUs are harder to get",
            "Run `unspent connect` with the id of a Google Cloud project.",
        )
    return Check(name, Status.OK, "a Google Cloud project is set for GPU requests")


def _check_uv(_: Studio) -> Check:
    if shutil.which("uv") is None:
        return Check(
            "uv", Status.OPTIONAL, "needed to clone voices", "See https://docs.astral.sh/uv/."
        )
    return Check("uv", Status.OK, "can prepare voice cloning")
