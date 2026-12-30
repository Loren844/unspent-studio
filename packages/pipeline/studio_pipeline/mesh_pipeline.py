"""3D model quotes, Colab GPU generation, and local 0-CU 3D-print preparation."""

import hashlib
import json
import logging
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from studio_core.compute.base import (
    ComputeError,
    ComputeProvider,
    Estimate,
    Gpu,
    GpuUnavailableError,
    LimitReachedError,
    MeshTask,
    NothingToStopError,
    SessionLimits,
    TaskState,
    TaskStatus,
)
from studio_core.errors import ApprovalError, NotReadyError, StudioError
from studio_core.mesh_prep import prepare_for_print, read_glb
from studio_core.mesh_schema import (
    VIEW_ORDER,
    MeshProject,
    PrintExportAsset,
    mesh_fingerprint,
    print_export_fingerprint,
)
from studio_core.mesh_store import LoadedMeshProject, MeshStore
from studio_core.models import MeshModel, MeshOutputMode, ViewSlot
from studio_core.schema import Asset, AssetState

from studio_pipeline.assets import install_file, partial_path
from studio_pipeline.jobs import JobContext, SessionReport
from studio_pipeline.quotes import Approval

logger = logging.getLogger(__name__)
_SECONDS_PER_HOUR = 3600


@dataclass(frozen=True, slots=True)
class MeshQuote:
    """Cost and runtime estimate for generating one 3D model."""

    id: str
    gpu: Gpu
    model: MeshModel
    mode: MeshOutputMode
    view_count: int
    estimate: Estimate
    suggested_max_units: float


def build_mesh_task(project: MeshProject, root: Path) -> MeshTask:
    """Build a GPU `MeshTask` from the project's uploaded views and settings."""
    if ViewSlot.FRONT not in project.views:
        raise NotReadyError(
            "No front reference photo uploaded yet.",
            hint="Upload at least a front photo before generating a 3D model.",
        )
    views: list[tuple[str, Path]] = []
    for slot in VIEW_ORDER:
        view = project.views.get(slot)
        if view is None:
            continue
        path = root / view.path
        if not path.is_file():
            raise NotReadyError(
                f"The {slot.value} photo file is missing.",
                hint=f"Upload the {slot.value} reference photo again.",
            )
        views.append((slot.value, path))
    return MeshTask(
        scene_id=project.id,
        model=project.resolved_model,
        views=tuple(views),
        mode=project.mode,
        seed=project.seed,
        target_faces=project.target_faces,
        texture_size=project.texture_size,
        remove_background=project.remove_background,
    )


def make_mesh_quote(
    provider: ComputeProvider, project: MeshProject, root: Path, gpu: Gpu | None = None
) -> MeshQuote:
    """Estimate the Colab cost of generating this 3D model without spending anything."""
    task = build_mesh_task(project, root)
    chosen_gpu = gpu or Gpu.L4
    estimate = provider.estimate([task], chosen_gpu)
    payload = [
        provider.name,
        chosen_gpu,
        mesh_fingerprint(project),
        asdict(task),
    ]
    canonical = json.dumps(payload, sort_keys=True, default=str)
    quote_id = hashlib.sha256(canonical.encode()).hexdigest()[:12]
    return MeshQuote(
        id=quote_id,
        gpu=chosen_gpu,
        model=task.model,
        mode=project.mode,
        view_count=len(task.views),
        estimate=estimate,
        suggested_max_units=float(max(1.0, math.ceil(estimate.units * 1.5))),
    )


def check_mesh_approval(quote: MeshQuote, approval: Approval) -> SessionLimits:
    """Verify the user approved this exact 3D configuration and safe limits."""
    if approval.quote_id != quote.id:
        raise ApprovalError(
            "The 3D model settings or photos changed since this estimate. Nothing was started.",
            hint="Ask for a new estimate and approve it.",
        )
    for limit in (approval.max_units, approval.max_minutes):
        if not math.isfinite(limit) or limit <= 0:
            raise ApprovalError("The unit and time limits must be positive numbers.")
    if approval.max_units < quote.estimate.units:
        raise ApprovalError(
            f"The limit of {approval.max_units:g} units is below the estimate of "
            f"{quote.estimate.units:g}.",
            hint="Raise the limit or switch to L4 / print geometry-only mode.",
        )
    return SessionLimits(max_minutes=approval.max_minutes, max_units=approval.max_units)


def release_mesh_interrupted(project: MeshProject) -> None:
    """Put an in-progress mesh back to pending if its job stopped before finishing."""
    if project.mesh.state in (AssetState.QUEUED, AssetState.RUNNING):
        project.mesh = Asset(state=AssetState.PENDING)


def prepare_mesh_print_local(store: MeshStore, model_id: str) -> LoadedMeshProject:
    """Run local 0-CU print preparation (STL, 3MF, preview GLB & diagnostics)."""
    loaded = store.load(model_id)
    project = loaded.project
    if project.mesh.state is not AssetState.DONE or not project.mesh.path:
        raise NotReadyError(
            "No 3D mesh has been generated yet.",
            hint="Generate the 3D model first before preparing print files.",
        )
    source_glb = loaded.root / project.mesh.path
    if not source_glb.is_file():
        raise NotReadyError(
            "The generated 3D mesh file is missing.",
            hint="Generate the 3D model again.",
        )
    mode = project.mode if project.mode.is_print else MeshOutputMode.PRINT_RESIN
    fp = print_export_fingerprint(project)
    stl_rel = f"outputs/print-{fp}.stl"
    threemf_rel = f"outputs/print-{fp}.3mf"
    preview_rel = f"outputs/preview-{fp}.glb"
    report = prepare_for_print(
        source_glb,
        mode=mode,
        config=project.print_config,
        stl_out=loaded.root / stl_rel,
        threemf_out=loaded.root / threemf_rel,
        preview_glb_out=loaded.root / preview_rel,
        title=project.title,
    )
    export = PrintExportAsset(
        state=AssetState.DONE,
        stl_path=stl_rel,
        threemf_path=threemf_rel,
        preview_glb_path=preview_rel,
        fingerprint=fp,
        report=report,
    )

    def apply_export(current: MeshProject) -> None:
        current.print_export = export

    return store.update(model_id, apply_export)


class MeshRenderRunner:
    """Runs one 3D generation task on Colab and guarantees VM shutdown afterwards."""

    def __init__(
        self,
        store: MeshStore,
        provider: ComputeProvider,
        context: JobContext,
        *,
        poll_seconds: float,
    ) -> None:
        self._store = store
        self._provider = provider
        self._context = context
        self._model_id = context.job.project_id
        self._poll_seconds = poll_seconds

    def run(
        self,
        task: MeshTask,
        gpu: Gpu,
        limits: SessionLimits,
        *,
        allow_fallback: bool,
        open_notebook: bool = False,
    ) -> str:
        self._set_mesh_state(AssetState.QUEUED)
        may_be_running = True
        try:
            self._start(
                task,
                gpu,
                limits,
                allow_fallback=allow_fallback and not open_notebook,
                open_notebook=open_notebook,
            )
            self._context.check_cancelled()
            self._check_limits(limits)
            self._set_mesh_state(AssetState.RUNNING)
            self._context.report(f"Generating 3D model ({task.model.value})", progress=0.05)
            handle = self._provider.submit(task)
            status = self._wait(handle, limits)
            if status.state is not TaskState.DONE:
                error = status.error or "3D generation failed on the GPU."
                self._set_mesh_failed(error)
                raise ComputeError(error)
            self._save_glb(task, handle, status)
        except NothingToStopError:
            may_be_running = False
            self._context.replace(session=None)
            raise
        finally:
            if may_be_running:
                self._stop()

        # Local 0-CU print preparation runs AFTER the Colab VM is already stopped!
        loaded = self._store.load(self._model_id)
        if loaded.project.mode.is_print:
            self._context.report("Preparing STL & 3MF print files locally (0 CU)", progress=0.96)
            prepare_mesh_print_local(self._store, self._model_id)
            return "3D model generated and print files (STL/3MF) prepared."
        return "3D model generated."

    def _start(
        self,
        task: MeshTask,
        gpu: Gpu,
        limits: SessionLimits,
        *,
        allow_fallback: bool,
        open_notebook: bool,
    ) -> None:
        candidates = [Gpu.A100, Gpu.L4] if gpu is Gpu.A100 and allow_fallback else [gpu]
        for candidate in candidates:
            self._context.check_cancelled()
            self._context.replace(
                session=SessionReport(
                    gpu=candidate,
                    simulated=self._provider.simulated,
                    max_units=limits.max_units,
                    expected_minutes=self._provider.estimate([task], candidate).minutes,
                )
            )
            try:
                self._provider.start(
                    candidate, [task], limits, self._progress, open_notebook=open_notebook
                )
            except GpuUnavailableError:
                if candidate is candidates[-1]:
                    raise
                self._context.report(f"No {candidate} available, falling back to L4")
            else:
                return

    def _progress(self, message: str) -> None:
        self._context.report(message)
        session = self._context.job.session
        rate = self._provider.status().units_per_hour
        if session is not None and rate and not session.units_per_hour:
            self._context.replace(session=session.model_copy(update={"units_per_hour": rate}))
        self._context.check_cancelled()

    def _wait(self, handle: str, limits: SessionLimits) -> TaskStatus:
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
            self._context.report(progress=0.05 + 0.85 * status.progress)
            time.sleep(self._poll_seconds)

    def _save_glb(self, task: MeshTask, handle: str, status: TaskStatus) -> None:
        del task
        loaded = self._store.load(self._model_id)
        fp = mesh_fingerprint(loaded.project)
        relative = f"outputs/mesh-{fp}.glb"
        previous = loaded.project.mesh.path
        part = partial_path(loaded.root, f"mesh-{fp}", "glb")
        try:
            self._provider.download(handle, part)
            # Validate GLB readability before accepting it.
            read_glb(part)
        except Exception:
            part.unlink(missing_ok=True)
            raise
        install_file(part, loaded.root, relative, replaces=previous)
        rate = self._provider.status().units_per_hour
        cost = round(status.compute_seconds / _SECONDS_PER_HOUR * rate, 4)

        def record(project: MeshProject) -> None:
            project.mesh = Asset(
                state=AssetState.DONE,
                path=relative,
                fingerprint=fp,
                simulated=self._provider.simulated,
                compute_seconds=round(status.compute_seconds, 2),
                units=cost,
            )

        self._store.update(self._model_id, record)
        self._context.report(completed=1, progress=0.92)

    def _check_limits(self, limits: SessionLimits) -> None:
        status = self._provider.status()
        self._report_session()
        if status.units_used >= limits.max_units:
            raise LimitReachedError(
                f"The approved limit of {limits.max_units:g} units was reached.",
                hint="Approve a new estimate to retry.",
            )
        if status.elapsed_seconds >= limits.max_minutes * 60:
            raise LimitReachedError(
                f"The approved limit of {limits.max_minutes:g} minutes was reached.",
                hint="Approve a new estimate to retry.",
            )

    def _stop(self) -> None:
        try:
            final = self._provider.stop()
        except StudioError:
            logger.exception("Could not confirm that the Colab VM stopped")
            self._report_session(stopped=False)
            raise
        self._report_session(stopped=True, units_used=final.units_used)

    def _report_session(
        self, *, stopped: bool | None = None, units_used: float | None = None
    ) -> None:
        session = self._context.job.session
        if session is None:
            return
        live = self._provider.status()
        changes: dict[str, object] = {
            "units_used": round(live.units_used if units_used is None else units_used, 4),
            "units_per_hour": live.units_per_hour or session.units_per_hour,
        }
        if stopped is not None:
            changes["stopped"] = stopped
        self._context.replace(session=session.model_copy(update=changes))

    def _set_mesh_state(self, state: AssetState) -> None:
        def change(project: MeshProject) -> None:
            project.mesh = project.mesh.model_copy(update={"state": state, "error": None})

        self._store.update(self._model_id, change)

    def _set_mesh_failed(self, error: str) -> None:
        def change(project: MeshProject) -> None:
            project.mesh = project.mesh.model_copy(
                update={"state": AssetState.FAILED, "error": error}
            )

        self._store.update(self._model_id, change)
