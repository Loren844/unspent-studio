"""Where the studio keeps its data, and which compute provider it uses."""

import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from studio_core.errors import StudioError


class ProviderId(StrEnum):
    COLAB = "colab"
    SIMULATED = "simulated"


@dataclass(frozen=True, slots=True)
class Settings:
    home: Path
    state: Path
    """Machine-level files: locks, the SSH key and the record of the running VM."""
    provider: ProviderId = ProviderId.COLAB

    @property
    def projects(self) -> Path:
        return self.home / "projects"

    @property
    def voices(self) -> Path:
        return self.home / "voices"

    @property
    def models3d(self) -> Path:
        return self.home / "models3d"

    @classmethod
    def from_environment(cls) -> "Settings":
        home = os.environ.get("UNSPENT_HOME")
        provider = os.environ.get("UNSPENT_PROVIDER", ProviderId.COLAB.value)
        try:
            chosen = ProviderId(provider)
        except ValueError as error:
            raise StudioError(
                f"UNSPENT_PROVIDER is '{provider}', which is not a known provider.",
                hint=f"Use one of: {', '.join(ProviderId)}.",
            ) from error
        return cls(
            home=Path(home).expanduser() if home else _default_home(),
            state=_state_folder(),
            provider=chosen,
        )


def _default_home() -> Path:
    """The repository when running from a clone, so projects sit next to the code."""
    root = Path(__file__).resolve().parents[3]
    if (root / "packages" / "pipeline").is_dir():
        return root
    return Path.home() / "unspent-studio"


def _state_folder() -> Path:
    base = os.environ.get("XDG_STATE_HOME")
    return (Path(base) if base else Path.home() / ".local" / "state") / "unspent-studio"
