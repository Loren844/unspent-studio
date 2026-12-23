"""Verified downloads into the user's cache folder."""

import hashlib
import os
import urllib.request
from pathlib import Path

from studio_core.errors import StudioError

_CHUNK_BYTES = 1 << 20


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "unspent-studio"


def fetch(url: str, sha256: str, destination: Path) -> Path:
    """Download `url` once. The file only appears under its final name when it is intact."""
    if destination.is_file():
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(f"{destination.name}.{os.getpid()}.part")
    digest = hashlib.sha256()
    try:
        with (
            urllib.request.urlopen(url, timeout=60) as response,  # noqa: S310 - https constants
            partial.open("wb") as file,
        ):
            while chunk := response.read(_CHUNK_BYTES):
                digest.update(chunk)
                file.write(chunk)
        if digest.hexdigest() != sha256:
            raise StudioError(f"{destination.name} was corrupted in transit.", hint="Try again.")
        partial.replace(destination)
    except OSError as error:
        raise StudioError(
            f"Could not download {destination.name}: {error}.", hint="Check your connection."
        ) from error
    finally:
        partial.unlink(missing_ok=True)
    return destination
