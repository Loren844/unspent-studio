"""Runs a batch of GPU tasks in one compute session.

Every result is saved to the project the moment it exists, so an interrupted batch loses at most
the scene in progress. The session is always stopped, whatever happens in between.
"""

import logging
import time
from collections.abc import Callable, Sequence

from studio_core.compute.base import (
    ComputeError,
    ComputeProvider,
    Gpu,
    GpuUnavailableError,
    ImageTask,
    LimitReachedError,
    NothingToStopError,
    SessionLimits,
    Task,
    TaskState,
    TaskStatus,
)
from studio_core.errors import InvalidProjectError, StudioError
from studio_core.media import probe
from studio_core.schema import Asset, AssetState, Project, Review
from studio_core.store import LoadedProject, ProjectStore

from studio_pipeline.assets import install_file, partial_path
from studio_pipeline.jobs import JobContext, SessionReport
from studio_pipeline.results import Result, attach, expected_fingerprint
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
        repair_seconds: float = 300,
    ) -> None:
        self._store = store
        self._provider = provider
        self._context = context
        self._project_id = context.job.project_id
        self._poll_seconds = poll_seconds
        self._repair_seconds = repair_seconds

    def run(
        self,
        tasks: Sequence[Task],
        gpu: Gpu,
        limits: SessionLimits,
        *,
        allow_fallback: bool,
        open_notebook: bool = False,
    ) -> str:
        failed: list[str] = []
        completed = skipped = 0
        self._mark_queued(tasks)
        may_be_running = True
        try:
            self._start(
                tasks,
                gpu,
                limits,
                allow_fallback=allow_fallback and not open_notebook,
                open_notebook=open_notebook,
            )
            for index, task in enumerate(tasks):
                self._context.check_cancelled()
                self._check_limits(limits)
                try:
                    rendered = self._render(task, index, len(tasks), limits)
                except TaskFailedError as error:
                    failed.append(f"{self._name(task)}: {error}")
                    continue
                completed += rendered
                skipped += not rendered
                self._context.report(completed=completed)
        except NothingToStopError:
            may_be_running = False
            self._context.replace(session=None)
            raise
        finally:
            if may_be_running:
                self._stop()
        if failed:
            raise StudioError(
                f"{len(failed)} of {len(tasks)} scenes failed. {' '.join(failed)}",
                hint="Run the step again to retry only those.",
            )
        summary = f"Rendered {completed} scene{'s' if completed != 1 else ''}."
        if skipped:
            summary += f" Skipped {skipped} that changed after the start."
        return summary

    def _start(
        self,
        tasks: Sequence[Task],
        gpu: Gpu,
        limits: SessionLimits,
        *,
        allow_fallback: bool,
        open_notebook: bool = False,
    ) -> None:
        candidates = [Gpu.A100, Gpu.L4] if gpu is Gpu.A100 and allow_fallback else [gpu]
        for candidate in candidates:
            self._context.check_cancelled()
            self._context.replace(
                session=SessionReport(
                    gpu=candidate,
                    simulated=self._provider.simulated,
                    max_units=limits.max_units,
                    expected_minutes=self._provider.estimate(tasks, candidate).minutes,
                )
            )
            try:
                self._provider.start(
                    candidate, tasks, limits, self._progress, open_notebook=open_notebook
                )
            except GpuUnavailableError:
                if candidate is candidates[-1]:
                    raise
                self._context.report(f"No {candidate} available, trying a smaller GPU")
            else:
                return

    def _progress(self, message: str) -> None:
        """Called during start-up, which takes minutes and must stay cancellable."""
        self._context.report(message)
        session = self._context.job.session
        rate = self._provider.status().units_per_hour
        if session is not None and rate and not session.units_per_hour:
            # From here on a machine may exist: the interface asks again what is running.
            self._context.replace(session=session.model_copy(update={"units_per_hour": rate}))
        self._context.check_cancelled()

    def _render(self, task: Task, index: int, total: int, limits: SessionLimits) -> bool:
        """False when the scene was edited or its keyframe rejected since the batch began."""
        for attempt in range(1, ATTEMPTS_PER_SCENE + 1):
            fingerprint = self._wanted_fingerprint(task)
            if fingerprint is None:
                return False
            self._set_running(task)
            suffix = f", attempt {attempt}" if attempt > 1 else ""
            self._context.report(f"Rendering {self._name(task)}{suffix}", progress=index / total)
            handle = self._provider.submit(task)
            status = self._wait(handle, index, total, limits)
            if status.state is TaskState.DONE:
                self._save(task, handle, status, fingerprint)
                return True
            logger.warning("%s failed: %s", self._name(task), status.error)
        self._set_failed(task, status.error or "Unknown error.")
        raise TaskFailedError(status.error or "Unknown error.")

    def _wanted_fingerprint(self, task: Task) -> str | None:
        """Checked right before paying for a scene. None when it must not be rendered."""
        loaded = self._load()
        scene = loaded.project.scene(task.scene_id)
        if scene is None or not is_current(loaded.project, loaded.root, task):
            return None
        is_image = isinstance(task, ImageTask)
        if not is_image and scene.image.review is not Review.APPROVED:
            return None
        return expected_fingerprint(loaded.project, task.scene_id, is_image=is_image)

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
        try:
            self._context.report("Stopping the machine")
        except OSError:
            # A full disk must never keep a paid machine running.
            logger.exception("Could not write the job file")
        final = self._provider.stop()
        session = self._context.job.session
        if session is not None:
            units = max(session.units_used, final.units_used)
            self._context.replace(
                session=session.model_copy(update={"units_used": units, "stopped": True})
            )

    def _save(self, task: Task, handle: str, status: TaskStatus, fingerprint: str) -> None:
        folder = self._store.folder(self._project_id)
        is_image = isinstance(task, ImageTask)
        partial = partial_path(folder, task.scene_id, "png" if is_image else "mp4")
        self._provider.download(handle, partial)
        rate = self._provider.status().units_per_hour
        result = Result(
            scene_id=task.scene_id,
            is_image=is_image,
            fingerprint=fingerprint,
            media_seconds=probe(partial).seconds,
            compute_seconds=status.compute_seconds,
            units=round(status.compute_seconds / _SECONDS_PER_HOUR * rate, 4),
            simulated=self._provider.simulated,
        )
        # In place under its final name first: from here on, the file cannot be lost.
        install_file(partial, folder, result.path, replaces=None)
        updated = self._update(lambda project: attach(project, folder, result))
        asset = _asset(updated.project, task)
        if asset is None or asset.path != result.path:
            (folder / result.path).unlink(missing_ok=True)

    def _update(self, change: Callable[[Project], None]) -> LoadedProject:
        return self._when_readable(lambda: self._store.update(self._project_id, change))

    def _load(self) -> LoadedProject:
        return self._when_readable(lambda: self._store.load(self._project_id))

    def _when_readable[T](self, action: Callable[[], T]) -> T:
        """A typo in a hand edit must not end a paid batch: leave time to fix it."""
        deadline = time.monotonic() + self._repair_seconds
        while True:
            try:
                return action()
            except InvalidProjectError as error:
                if time.monotonic() >= deadline:
                    raise
                self._context.report(f"Waiting for you to fix the project file. {error}")
                self._context.check_cancelled()
                time.sleep(self._poll_seconds)

    def _mark_queued(self, tasks: Sequence[Task]) -> None:
        def change(project: Project) -> None:
            for task in tasks:
                asset = _asset(project, task)
                if asset is not None:
                    asset.state = AssetState.QUEUED
                    asset.error = None

        self._update(change)

    def _set_running(self, task: Task) -> None:
        def change(project: Project) -> None:
            asset = _asset(project, task)
            if asset is not None:
                asset.state = AssetState.RUNNING
                asset.attempts += 1

        self._update(change)

    def _set_failed(self, task: Task, error: str) -> None:
        def change(project: Project) -> None:
            asset = _asset(project, task)
            if asset is not None:
                asset.state = AssetState.FAILED
                asset.error = error

        self._update(change)

    def _name(self, task: Task) -> str:
        scene = self._load().project.scene(task.scene_id)
        return f"scene {scene.order}" if scene else "a deleted scene"


def _asset(project: Project, task: Task) -> Asset | None:
    scene = project.scene(task.scene_id)
    if scene is None:
        return None
    return scene.image if isinstance(task, ImageTask) else scene.video
