"""Where generated files live inside a project folder."""

import secrets
from pathlib import Path


def partial_path(folder: Path, name: str, extension: str) -> Path:
    """A scratch file on the same disk, so that moving it into place is instant."""
    scratch = folder / ".studio" / "partial"
    scratch.mkdir(parents=True, exist_ok=True)
    return scratch / f"{name}-{secrets.token_hex(4)}.{extension}"


def install_file(partial: Path, folder: Path, destination: str, *, replaces: str | None) -> str:
    """Move a finished file into place and delete the one it replaces.

    File names contain the fingerprint, so a changed asset gets a new URL and no browser cache
    ever shows the old one. Safe to call again after a success.
    """
    target = folder / destination
    target.parent.mkdir(parents=True, exist_ok=True)
    if partial.exists():
        partial.replace(target)
    if replaces is not None and replaces != destination:
        (folder / replaces).unlink(missing_ok=True)
    return destination
