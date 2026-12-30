"""A compute provider without a GPU, for development, tests and the public demo.

It produces real PNG and MP4 files, and can misbehave on purpose: refuse a GPU, fail a task, drop
the connection or be slow.
"""

import tempfile
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from studio_core.compute.base import (
    Account,
    ComputeError,
    ConnectionLostError,
    Estimate,
    Gpu,
    GpuUnavailableError,
    ImageTask,
    MachineState,
    MeshTask,
    Progress,
    SessionLimits,
    SessionState,
    SessionStatus,
    Task,
    TaskState,
    TaskStatus,
)
from studio_core.compute.placeholder import draw_placeholder
from studio_core.media import ffmpeg
from studio_core.mesh_prep import make_placeholder_figurine, write_glb

_UNITS_PER_HOUR = {Gpu.L4: 2.0, Gpu.A100: 8.0}
_STARTUP_SECONDS = 60.0
_SECONDS_PER_IMAGE = 10.0
_SECONDS_PER_CLIP = 60.0
_SECONDS_PER_MESH = 35.0
_SECONDS_PER_PRINT_MESH = 20.0


@dataclass(slots=True)
class Faults:
    """Problems to simulate."""

    unavailable_gpus: frozenset[Gpu] = frozenset()
    failures: Counter[str] = field(default_factory=Counter)
    """How many times the task of each scene fails before it succeeds."""
    disconnect_after: int | None = None
    """Lose the machine once this many results were downloaded."""


@dataclass(slots=True)
class _Running:
    task: Task
    started: float
    fails: bool


class FakeProvider:
    name = "simulated"
    simulated = True

    def __init__(
        self,
        *,
        faults: Faults | None = None,
        task_seconds: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.faults = faults or Faults()
        self.stop_calls = 0
        self.submitted: list[Task] = []
        self._task_seconds = task_seconds
        self._clock = clock
        self._tasks: dict[str, _Running] = {}
        self._downloads = 0
        self._units = 0.0
        self._status = SessionStatus(SessionState.STOPPED)

    def account(self) -> Account:
        if self._status.state is SessionState.STOPPED:
            return Account(connected=True)
        return Account(
            connected=True, active_sessions=("simulated-session",), machine=MachineState.RUNNING
        )

    def estimate(self, tasks: Sequence[Task], gpu: Gpu) -> Estimate:
        seconds = _STARTUP_SECONDS + sum(self._simulated_seconds(task) for task in tasks)
        rate = _UNITS_PER_HOUR[gpu]
        return Estimate(
            gpu=gpu,
            minutes=round(seconds / 60, 1),
            units=round(seconds / 3600 * rate, 2),
            units_per_hour=rate,
            measured=False,
            simulated=True,
            notes=("Simulated render: nothing is spent.",),
        )

    def start(
        self,
        gpu: Gpu,
        tasks: Sequence[Task],
        limits: SessionLimits,
        progress: Progress,
        *,
        open_notebook: bool = False,
    ) -> None:
        del tasks, limits, open_notebook
        progress(f"Starting a simulated {gpu}")
        if gpu in self.faults.unavailable_gpus:
            raise GpuUnavailableError(f"No {gpu} is available right now.", hint="Try again later.")
        self._units = 0.0
        self._status = SessionStatus(SessionState.READY, gpu, units_per_hour=_UNITS_PER_HOUR[gpu])

    def status(self) -> SessionStatus:
        return SessionStatus(
            self._status.state,
            self._status.gpu,
            units_used=round(self._units, 4),
            units_per_hour=self._status.units_per_hour,
        )

    def submit(self, task: Task) -> str:
        self._require_connection()
        handle = f"task-{len(self.submitted) + 1}"
        fails = self.faults.failures[task.scene_id] > 0
        if fails:
            self.faults.failures[task.scene_id] -= 1
        self.submitted.append(task)
        self._tasks[handle] = _Running(task, self._clock(), fails)
        return handle

    def poll(self, handle: str) -> TaskStatus:
        self._require_connection()
        running = self._tasks[handle]
        elapsed = self._clock() - running.started
        if elapsed < self._task_seconds:
            return TaskStatus(TaskState.RUNNING, progress=elapsed / self._task_seconds)
        if running.fails:
            return TaskStatus(TaskState.FAILED, error="Simulated failure.")
        seconds = self._simulated_seconds(running.task)
        return TaskStatus(TaskState.DONE, progress=1.0, compute_seconds=seconds)

    def download(self, handle: str, destination: Path) -> None:
        self._require_connection()
        task = self._tasks.pop(handle).task
        if isinstance(task, ImageTask):
            draw_placeholder(task.width, task.height, task.seed, task.prompt).save(destination)
        elif isinstance(task, MeshTask):
            write_glb(make_placeholder_figurine(task.seed), destination)
        else:
            _animate(task.keyframe, destination, frames=task.frames, fps=task.fps)
        self._units += self._simulated_seconds(task) / 3600 * self._status.units_per_hour
        self._downloads += 1
        if self._downloads == self.faults.disconnect_after:
            self._status = SessionStatus(SessionState.LOST, self._status.gpu)

    def cancel(self, handle: str) -> None:
        self._tasks.pop(handle, None)

    def stop(self) -> SessionStatus:
        self.stop_calls += 1
        self._tasks.clear()
        final = self.status()
        self._status = SessionStatus(SessionState.STOPPED)
        return SessionStatus(SessionState.STOPPED, final.gpu, units_used=final.units_used)

    def _require_connection(self) -> None:
        if self._status.state is SessionState.LOST:
            raise ConnectionLostError("The simulated machine stopped answering.")
        if self._status.state is not SessionState.READY:
            raise ComputeError("The simulated machine is not running.")

    @staticmethod
    def _simulated_seconds(task: Task) -> float:
        if isinstance(task, ImageTask):
            return _SECONDS_PER_IMAGE
        if isinstance(task, MeshTask):
            return _SECONDS_PER_PRINT_MESH if task.mode.is_print else _SECONDS_PER_MESH
        return _SECONDS_PER_CLIP


def _animate(keyframe: Path, output: Path, *, frames: int, fps: int) -> None:
    """Slow push-in on the keyframe. Scaling up first keeps the zoom free of jitter."""
    zoom = (
        f"scale=1080:-2,zoompan=z='1+0.12*on/{frames}':x='iw/2-(iw/zoom/2)'"
        f":y='ih/2-(ih/zoom/2)':d={frames}:s=480x832:fps={fps}"
    )
    with tempfile.TemporaryDirectory(prefix="studio-") as work:
        clip = Path(work) / "clip.mp4"
        ffmpeg(
            [
                *("-i", str(keyframe), "-vf", zoom, "-frames:v", str(frames)),
                *("-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"),
                *("-map_metadata", "-1", str(clip)),
            ]
        )
        output.write_bytes(clip.read_bytes())
