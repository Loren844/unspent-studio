"""Runs a batch of GPU tasks in one compute session.

Every result is saved to the project the moment it exists, so an interrupted batch loses at most
the scene in progress. The session is always stopped, whatever happens in between.
"""

import logging
import time
from collections.abc import Sequence

from studio_core.compute.base import (
    ComputeError,
    ComputeProvider,
    Gpu,
    GpuUnavailableError,
    ImageTask,
    LimitReachedError,
    SessionLimits,
    Task,
    TaskState,
    TaskStatus,
)
from studio_core.errors import StudioError
from studio_core.fingerprints import image_fingerprint, video_fingerprint
from studio_core.media import probe
from studio_core.schema import Asset, AssetState, ImageAsset, Project, Review, Scene, TimedAsset
from studio_core.store import ProjectStore

from studio_pipeline.assets import install_file, partial_path
from studio_pipeline.jobs import JobContext, SessionReport
from studio_pipeline.tasks import is_current

ATTEMPTS_PER_SCENE = 2
_SECONDS_PER_HOUR = 3600

logger = logging.getLogger(__name__)


class TaskFailedError(ComputeError):
    """One scene failed. The batch goes on with the others."""


class RenderBatch:
    def __init__(
        self,
        store: ProjectStore,
        provider: ComputeProvider,
        context: JobContext,
        *,
        poll_seconds: float,
    ) -> None:
        self._store = store
        self._provider = provider
        self._context = context
        self._project_id = context.job.project_id
        self._poll_seconds = poll_seconds

    def run(
        self, tasks: Sequence[Task], gpu: Gpu, limits: SessionLimits, *, allow_fallback: bool
    ) -> str:
        failed: list[str] = []
        self._mark_queued(tasks)
        try:
            self._start(tasks, gpu, limits, allow_fallback=allow_fallback)
            for index, task in enumerate(tasks):
                self._context.check_cancelled()
                self._check_limits(limits)
                try:
                    self._render(task, index, len(tasks), limits)
                except TaskFailedError as error:
                    failed.append(f"{self._name(task)}: {error}")
                self._context.report(completed=index + 1 - len(failed))
        finally:
            self._stop()
        if failed:
            raise StudioError(
                f"{len(failed)} of {len(tasks)} scenes failed. {' '.join(failed)}",
                hint="Run the step again to retry only those.",
            )
        return f"Rendered {len(tasks)} scene{'s' if len(tasks) != 1 else ''}."

    def _start(
        self, tasks: Sequence[Task], gpu: Gpu, limits: SessionLimits, *, allow_fallback: bool
    ) -> None:
        candidates = [Gpu.A100, Gpu.L4] if gpu is Gpu.A100 and allow_fallback else [gpu]
        for candidate in candidates:
            self._context.check_cancelled()
            self._context.replace(
                session=SessionReport(
                    gpu=candidate, simulated=self._provider.simulated, max_units=limits.max_units
                )
            )
            try:
                self._provider.start(candidate, tasks, limits, self._progress)
            except GpuUnavailableError:
                if candidate is candidates[-1]:
                    raise
                self._context.report(f"No {candidate} available, trying a smaller GPU")
            else:
                return

    def _progress(self, message: str) -> None:
        """Called during start-up, which takes minutes and must stay cancellable."""
        self._context.report(message)
        self._context.check_cancelled()

    def _render(self, task: Task, index: int, total: int, limits: SessionLimits) -> None:
        for attempt in range(1, ATTEMPTS_PER_SCENE + 1):
            self._set_running(task)
            suffix = f", attempt {attempt}" if attempt > 1 else ""
            self._context.report(f"Rendering {self._name(task)}{suffix}", progress=index / total)
            handle = self._provider.submit(task)
            status = self._wait(handle, index, total, limits)
            if status.state is TaskState.DONE:
                self._save(task, handle, status)
                return
            logger.warning("%s failed: %s", self._name(task), status.error)
        self._set_failed(task, status.error or "Unknown error.")
        raise TaskFailedError(status.error or "Unknown error.")

    def _wait(self, handle: str, index: int, total: int, limits: SessionLimits) -> TaskStatus:
        while True:
            try:
                self._context.check_cancelled()
                self._check_limits(limits)
            except Exception:
                self._provider.cancel(handle)
                raise
            status = self._provider.poll(handle)
            if status.state in (TaskState.DONE, TaskState.FAILED):
                return status
            self._context.report(progress=(index + status.progress) / total)
            time.sleep(self._poll_seconds)

    def _check_limits(self, limits: SessionLimits) -> None:
        status = self._provider.status()
        self._report_session()
        if status.units_used >= limits.max_units:
            raise LimitReachedError(
                f"The approved limit of {limits.max_units:g} units was reached.",
                hint="Finished scenes were kept. Approve a new estimate to continue.",
            )
        if status.elapsed_seconds >= limits.max_minutes * 60:
            raise LimitReachedError(
                f"The approved limit of {limits.max_minutes:g} minutes was reached.",
                hint="Finished scenes were kept. Approve a new estimate to continue.",
            )

    def _report_session(self, *, stopped: bool = False) -> None:
        session = self._context.job.session
        if session is None:
            return
        status = self._provider.status()
        self._context.replace(
            session=session.model_copy(
                update={
                    "units_used": max(session.units_used, status.units_used),
                    "units_per_hour": status.units_per_hour or session.units_per_hour,
                    "stopped": stopped,
                }
            )
        )

    def _stop(self) -> None:
        self._context.report("Stopping the machine")
        final = self._provider.stop()
        session = self._context.job.session
        if session is not None:
            units = max(session.units_used, final.units_used)
            self._context.replace(
                session=session.model_copy(update={"units_used": units, "stopped": True})
            )

    def _save(self, task: Task, handle: str, status: TaskStatus) -> None:
        folder = self._store.folder(self._project_id)
        is_image = isinstance(task, ImageTask)
        partial = partial_path(folder, task.scene_id, "png" if is_image else "mp4")
        self._provider.download(handle, partial)
        info = probe(partial)
        rate = self._provider.status().units_per_hour
        units = round(status.compute_seconds / _SECONDS_PER_HOUR * rate, 4)

        def change(project: Project) -> None:
            scene = project.scene(task.scene_id)
            asset = _asset(project, task)
            if scene is None or asset is None:
                return
            fingerprint = _fingerprint(project, scene, is_image=is_image)
            if fingerprint is None or not is_current(project, folder, task):
                asset.state = AssetState.PENDING
                return
            name = f"image-{fingerprint}.png" if is_image else f"video-{fingerprint}.mp4"
            asset.path = install_file(
                partial, folder, f"assets/{scene.id}/{name}", replaces=asset.path
            )
            asset.fingerprint = fingerprint
            asset.state = AssetState.DONE
            asset.error = None
            asset.compute_seconds = round(status.compute_seconds, 1)
            asset.units = units
            if isinstance(asset, ImageAsset):
                asset.review = Review.PENDING
            if isinstance(asset, TimedAsset):
                asset.media_seconds = round(info.seconds, 3)

        self._store.update(self._project_id, change)
        partial.unlink(missing_ok=True)

    def _mark_queued(self, tasks: Sequence[Task]) -> None:
        def change(project: Project) -> None:
            for task in tasks:
                asset = _asset(project, task)
                if asset is not None:
                    asset.state = AssetState.QUEUED
                    asset.error = None

        self._store.update(self._project_id, change)

    def _set_running(self, task: Task) -> None:
        def change(project: Project) -> None:
            asset = _asset(project, task)
            if asset is not None:
                asset.state = AssetState.RUNNING
                asset.attempts += 1

        self._store.update(self._project_id, change)

    def _set_failed(self, task: Task, error: str) -> None:
        def change(project: Project) -> None:
            asset = _asset(project, task)
            if asset is not None:
                asset.state = AssetState.FAILED
                asset.error = error

        self._store.update(self._project_id, change)

    def _name(self, task: Task) -> str:
        scene = self._store.load(self._project_id).project.scene(task.scene_id)
        return f"scene {scene.order}" if scene else "a deleted scene"


def _asset(project: Project, task: Task) -> Asset | None:
    scene = project.scene(task.scene_id)
    if scene is None:
        return None
    return scene.image if isinstance(task, ImageTask) else scene.video


def _fingerprint(project: Project, scene: Scene, *, is_image: bool) -> str | None:
    if is_image:
        return image_fingerprint(project, scene)
    return video_fingerprint(project, scene)
