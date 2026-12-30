"""Contract between the pipeline and whatever machine runs the models.

The pipeline is the only caller. It opens one session per batch, submits tasks one by one, saves
each result as soon as it exists, and always calls `stop`, including on errors and Ctrl+C.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from studio_core.errors import NotReadyError, StudioError
from studio_core.models import ImageModel, MeshModel, MeshOutputMode, VideoModel

type Progress = Callable[[str], None]
"""Receives short, user-facing descriptions of long steps."""


class Gpu(StrEnum):
    L4 = "L4"
    A100 = "A100"


class SessionState(StrEnum):
    STOPPED = "stopped"
    STARTING = "starting"
    READY = "ready"
    LOST = "lost"


class TaskState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ImageTask:
    scene_id: str
    model: ImageModel
    prompt: str
    width: int
    height: int
    seed: int


@dataclass(frozen=True, slots=True)
class VideoTask:
    scene_id: str
    model: VideoModel
    prompt: str
    keyframe: Path
    frames: int
    fps: int
    seed: int


@dataclass(frozen=True, slots=True)
class MeshTask:
    """A 3D mesh generation task from 1 to 4 reference views."""

    scene_id: str
    model: MeshModel
    views: tuple[tuple[str, Path], ...]
    """Ordered (slot, path) pairs, e.g. (('front', Path(...)), ('back', Path(...)))."""
    mode: MeshOutputMode
    seed: int
    target_faces: int
    texture_size: int
    remove_background: bool = True


type Task = ImageTask | VideoTask | MeshTask


@dataclass(frozen=True, slots=True)
class Estimate:
    gpu: Gpu
    minutes: float
    units: float
    units_per_hour: float
    measured: bool
    """True when based on earlier sessions of this machine, False for reference values."""
    simulated: bool = False
    notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SessionLimits:
    """Hard limits, enforced on the remote machine as well as here."""

    max_minutes: float
    max_units: float


@dataclass(frozen=True, slots=True)
class SessionStatus:
    state: SessionState
    gpu: Gpu | None = None
    elapsed_seconds: float = 0.0
    units_used: float = 0.0
    units_per_hour: float = 0.0


@dataclass(frozen=True, slots=True)
class TaskStatus:
    state: TaskState
    progress: float = 0.0
    error: str | None = None
    compute_seconds: float = 0.0


class MachineState(StrEnum):
    """Whether a machine started by this studio is running, whatever else the account runs."""

    NONE = "none"
    RUNNING = "running"
    UNCONFIRMED = "unconfirmed"


@dataclass(frozen=True, slots=True)
class Account:
    """What the compute backend knows about the user."""

    connected: bool
    balance: float | None = None
    active_sessions: tuple[str, ...] = field(default_factory=tuple)
    """Every session of the account, including notebooks opened elsewhere."""
    problem: str | None = None
    machine: MachineState = MachineState.NONE


class ComputeError(StudioError):
    """Base class for compute failures."""


class GpuUnavailableError(ComputeError):
    """The backend refused the requested GPU. Another one may still be available."""


class InsufficientUnitsError(ComputeError):
    """The account cannot pay for the session."""


class ConnectionLostError(ComputeError):
    """The machine stopped answering. Finished files are safe; the batch can be resumed."""


class LimitReachedError(ComputeError):
    """The session hit its approved time or unit limit."""


class NothingToStopError(NotReadyError):
    """The session was refused before anything was touched, and a stop could hit something else."""


class StopNotConfirmedError(ComputeError):
    """The machine may still be running and spending units. The user must check."""


class ComputeProvider(Protocol):
    """A place that runs image and video models."""

    @property
    def name(self) -> str: ...

    @property
    def simulated(self) -> bool:
        """True when results are placeholders and nothing is spent."""
        ...

    def account(self) -> Account: ...

    def estimate(self, tasks: Sequence[Task], gpu: Gpu) -> Estimate: ...

    def start(
        self,
        gpu: Gpu,
        tasks: Sequence[Task],
        limits: SessionLimits,
        progress: Progress,
        *,
        open_notebook: bool = False,
    ) -> None:
        """Bring a machine up with the models `tasks` need. Cleans up after itself on failure.

        With `open_notebook`, take over the machine the user opened by hand instead of asking for
        one. It is released at the end like any other.
        """
        ...

    def status(self) -> SessionStatus: ...

    def submit(self, task: Task) -> str:
        """Queue a task and return its handle."""
        ...

    def poll(self, handle: str) -> TaskStatus: ...

    def download(self, handle: str, destination: Path) -> None:
        """Copy the result of a finished task to `destination`."""
        ...

    def cancel(self, handle: str) -> None: ...

    def stop(self) -> SessionStatus:
        """Release the machine and confirm it is gone. Safe to call twice."""
        ...
