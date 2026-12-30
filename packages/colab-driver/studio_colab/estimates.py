"""How long and how expensive a batch will be.

Starts from reference values and switches to this account's own measurements as soon as there are
some. Colab does not publish its rates, and they change, so measuring is the only honest source.
"""

import json
import statistics
from collections.abc import Iterable, Sequence
from contextlib import suppress
from pathlib import Path

from filelock import FileLock
from studio_core.compute.base import Estimate, Gpu, ImageTask, MeshTask, Task
from studio_core.store import write_atomic

from studio_colab.workflows import WORKER

_REFERENCE_RATES = {Gpu.L4: 2.73, Gpu.A100: 9.59}
_REFERENCE_SETUP_SECONDS = 180
_REFERENCE_DOWNLOAD_BYTES_PER_SECOND = 200e6
_REFERENCE_SECONDS_PER_IMAGE = {
    ("flux2-klein-4b", Gpu.A100): 8.0,
    ("flux2-klein-4b", Gpu.L4): 15.0,
    ("qwen-image-2512", Gpu.A100): 15.0,
    ("qwen-image-2512", Gpu.L4): 27.0,
}
"""Spread over a short, the time the model takes to load for the first picture is included."""
_REFERENCE_SECONDS_PER_CLIP_SECOND = {
    ("wan2.2-i2v-14b", Gpu.A100): 28.0,
    ("wan2.2-i2v-14b", Gpu.L4): 40.0,
    ("ltx-2.5", Gpu.A100): 8.0,
    ("ltx-2.5", Gpu.L4): 16.0,
}
_REFERENCE_SECONDS_PER_MESH = {
    ("pixal3d", Gpu.L4): 190.0,
    ("pixal3d", Gpu.A100): 180.0,
    ("pixal3d-multiview", Gpu.L4): 210.0,
    ("pixal3d-multiview", Gpu.A100): 195.0,
    ("trellis2", Gpu.L4): 180.0,
    ("trellis2", Gpu.A100): 170.0,
    ("pixal3d-print", Gpu.L4): 105.0,
    ("pixal3d-print", Gpu.A100): 100.0,
    ("pixal3d-multiview-print", Gpu.L4): 120.0,
    ("pixal3d-multiview-print", Gpu.A100): 110.0,
    ("trellis2-print", Gpu.L4): 100.0,
    ("trellis2-print", Gpu.A100): 95.0,
    ("pixal3d-sculpt", Gpu.L4): 240.0,
    ("pixal3d-sculpt", Gpu.A100): 205.0,
    ("pixal3d-multiview-sculpt", Gpu.L4): 260.0,
    ("pixal3d-multiview-sculpt", Gpu.A100): 220.0,
}
_KEPT_SAMPLES = 20
_LOCK_SECONDS = 5


class Measurements:
    """Timings of earlier sessions, kept in a small JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def add(self, key: str, value: float) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        lock = FileLock(self._path.with_suffix(".lock"), timeout=_LOCK_SECONDS)
        # Other threads and processes add theirs too. One lost sample is not worth failing a render.
        with suppress(TimeoutError), lock:
            found = self._read()
            found[key] = [*found.get(key, []), round(value, 3)][-_KEPT_SAMPLES:]
            write_atomic(self._path, json.dumps(found, indent=2, sort_keys=True).encode())

    def median(self, key: str) -> float | None:
        samples = self._read().get(key)
        return statistics.median(samples) if samples else None

    def _read(self) -> dict[str, list[float]]:
        """Every time: renders started by an assistant measure from another process."""
        try:
            found: dict[str, list[float]] = json.loads(self._path.read_text())
        except (FileNotFoundError, ValueError):
            # Damaged counts as missing: the reference values take over until the next session.
            return {}
        return found


def rate_key(gpu: Gpu) -> str:
    return f"{gpu}/units_per_hour"


def setup_key(gpu: Gpu, models: Iterable[str]) -> str:
    return f"{gpu}/setup/{'+'.join(sorted(models))}"


def task_key(task: Task, gpu: Gpu) -> str:
    if isinstance(task, ImageTask):
        unit = "image"
    elif isinstance(task, MeshTask):
        unit = "mesh"
    else:
        unit = "clip_second"
    return f"{gpu}/{task.model.value}/seconds_per_{unit}"


def task_size(task: Task) -> float:
    """Images and 3D models count as one; clips by their length."""
    if isinstance(task, (ImageTask, MeshTask)):
        return 1.0
    return task.frames / task.fps


def download_bytes(models: Iterable[str]) -> int:
    catalogue = json.loads((WORKER / "models.json").read_text())
    return sum(
        size for model in models for source in catalogue[model] for size in source["files"].values()
    )


def _reference_seconds(task: Task, gpu: Gpu) -> float:
    if isinstance(task, ImageTask):
        return _REFERENCE_SECONDS_PER_IMAGE[task.model.value, gpu]
    if isinstance(task, MeshTask):
        return _REFERENCE_SECONDS_PER_MESH[task.model.value, gpu]
    return _REFERENCE_SECONDS_PER_CLIP_SECOND[task.model.value, gpu]


def expected_seconds(task: Task, gpu: Gpu, measurements: Measurements) -> float:
    per_unit = measurements.median(task_key(task, gpu)) or _reference_seconds(task, gpu)
    return per_unit * task_size(task)


def reference_rate(gpu: Gpu) -> float:
    return _REFERENCE_RATES[gpu]


def estimate(tasks: Sequence[Task], gpu: Gpu, measurements: Measurements) -> Estimate:
    models = {task.model.value for task in tasks}
    measured = True

    def pick(key: str, reference: float) -> float:
        nonlocal measured
        value = measurements.median(key)
        measured = measured and value is not None
        return reference if value is None else value

    download = download_bytes(models)
    seconds = pick(
        setup_key(gpu, models),
        _REFERENCE_SETUP_SECONDS + download / _REFERENCE_DOWNLOAD_BYTES_PER_SECOND,
    )
    for task in tasks:
        seconds += pick(task_key(task, gpu), _reference_seconds(task, gpu)) * task_size(task)
    rate = pick(rate_key(gpu), _REFERENCE_RATES[gpu])
    notes = [f"Includes about {download / 1e9:.0f} GB of model downloads on the VM."]
    if not measured:
        notes.append("Colab does not publish its rates: the first session measures yours.")
    return Estimate(
        gpu=gpu,
        minutes=round(seconds / 60, 1),
        units=round(seconds / 3600 * rate, 2),
        units_per_hour=rate,
        measured=measured,
        notes=tuple(notes),
    )
