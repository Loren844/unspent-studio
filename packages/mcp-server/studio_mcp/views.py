"""What the assistant sees: the useful part of a project, and the next thing to do."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel
from studio_core.mesh_store import LoadedMeshProject
from studio_core.models import ViewSlot
from studio_core.presets import image_model
from studio_core.schema import (
    AssetState,
    CaptionStyle,
    Language,
    PresetId,
    Project,
    Review,
    Scene,
)
from studio_core.store import LoadedProject
from studio_core.timing import is_too_long, longest_scene_seconds, scene_seconds
from studio_pipeline.jobs import Job, JobKind, JobState
from studio_pipeline.mesh_pipeline import MeshQuote
from studio_pipeline.production import Production, ProductionState, VideoQuote
from studio_pipeline.quotes import Quote, RenderKind


class SceneView(BaseModel):
    id: str
    narration: str
    image_prompt: str
    motion_prompt: str
    video_model: str
    seconds: float | None
    """Known once the narration is recorded."""
    narration_state: AssetState
    keyframe_state: AssetState
    keyframe_review: Review
    keyframe_file: str | None
    clip_state: AssetState
    problem: str | None

    @classmethod
    def of(cls, scene: Scene, root: Path) -> "SceneView":
        return cls(
            id=scene.id,
            narration=scene.narration,
            image_prompt=scene.image_prompt,
            motion_prompt=scene.motion_prompt,
            video_model=scene.video_model.value,
            seconds=scene_seconds(scene),
            narration_state=scene.voice.state,
            keyframe_state=scene.image.state,
            keyframe_review=scene.image.review,
            keyframe_file=str(root / scene.image.path) if scene.image.path else None,
            clip_state=scene.video.state,
            problem=_problem(scene),
        )


class ProjectView(BaseModel):
    id: str
    version: str
    """Send it back to `set_storyboard`, so that edits made elsewhere are never overwritten."""
    title: str
    topic: str
    language: Language
    preset: PresetId
    image_model: str
    voice: str
    captions: CaptionStyle
    scenes: list[SceneView]
    export_file: str | None
    next_step: str
    warnings: list[str]

    @classmethod
    def of(cls, loaded: LoadedProject) -> "ProjectView":
        project, root = loaded.project, loaded.root
        return cls(
            id=project.id,
            version=loaded.etag,
            title=project.title,
            topic=project.topic,
            language=project.language,
            preset=project.preset,
            image_model=image_model(project).value,
            voice=project.voice.voice,
            captions=project.captions,
            scenes=[SceneView.of(scene, root) for scene in project.scenes],
            export_file=str(root / project.export.path) if project.export.path else None,
            next_step=next_step(project),
            warnings=loaded.warnings,
        )


class CostView(BaseModel):
    quote_id: str
    kind: RenderKind
    gpu: str
    scene_ids: list[str]
    minutes: float
    units: float
    units_per_hour: float
    suggested_max_units: float
    basis: str
    simulated: bool
    notes: list[str]

    @classmethod
    def of(cls, quote: Quote) -> "CostView":
        estimate = quote.estimate
        return cls(
            quote_id=quote.id,
            kind=quote.kind,
            gpu=quote.gpu.value,
            scene_ids=list(quote.scene_ids),
            minutes=estimate.minutes,
            units=estimate.units,
            units_per_hour=estimate.units_per_hour,
            suggested_max_units=quote.suggested_max_units,
            basis="earlier sessions of this user" if estimate.measured else "reference values",
            simulated=estimate.simulated,
            notes=list(estimate.notes),
        )


class JobView(BaseModel):
    job_id: str
    project_id: str
    kind: JobKind
    state: JobState
    progress: float
    message: str
    error: str | None
    units_used: float | None
    machine_stopped: bool | None
    """False once the job has ended means the user must check their Colab sessions."""

    @classmethod
    def of(cls, job: Job) -> "JobView":
        session = job.session
        return cls(
            job_id=job.id,
            project_id=job.project_id,
            kind=job.kind,
            state=job.state,
            progress=job.progress,
            message=job.message,
            error=job.error,
            units_used=session.units_used if session else None,
            machine_stopped=session.stopped if session else None,
        )


class VideoCostView(BaseModel):
    quote_id: str
    clips_gpu: str
    pictures: int
    clips: int
    video_seconds: float
    """Estimated from the text until the narration is recorded."""
    minutes: float
    units: float
    suggested_max_units: float
    basis: str
    simulated: bool

    @classmethod
    def of(cls, quote: VideoQuote) -> "VideoCostView":
        return cls(
            quote_id=quote.id,
            clips_gpu=quote.clips_gpu.value,
            pictures=quote.pictures,
            clips=quote.clips,
            video_seconds=quote.seconds,
            minutes=quote.minutes,
            units=quote.units,
            suggested_max_units=quote.suggested_max_units,
            basis="earlier sessions of this user" if quote.measured else "reference values",
            simulated=quote.simulated,
        )


class VideoView(BaseModel):
    project_id: str
    state: ProductionState
    step: str
    detail: str | None
    next_try_at: datetime | None
    """Set while it waits for a GPU, which costs nothing."""
    step_progress: float | None
    units_used: float
    """An estimate from the time spent. Colab shows the exact balance."""
    max_units: float
    machine_stopped: bool | None
    error: str | None
    export_file: str | None

    @classmethod
    def of(cls, production: Production, loaded: LoadedProject, jobs: Sequence[Job]) -> "VideoView":
        """`jobs` are those of this production, newest first."""
        is_running = production.state is ProductionState.RUNNING
        latest = jobs[0] if jobs else None
        active = latest if is_running and latest and latest.state is JobState.RUNNING else None
        sessions = [job.session for job in jobs if job.session]
        in_progress = active.session.units_used if active and active.session else 0.0
        export = loaded.project.export.path
        return cls(
            project_id=loaded.project.id,
            state=production.state,
            step=production.message,
            detail=active.message if active else None,
            next_try_at=production.next_try_at,
            step_progress=active.progress if active else None,
            units_used=round(production.units_used + in_progress, 3),
            max_units=production.max_units,
            machine_stopped=all(item.stopped for item in sessions) if sessions else None,
            error=production.error,
            export_file=str(loaded.root / export) if export else None,
        )


def next_step(project: Project) -> str:
    scenes = project.scenes
    done = AssetState.DONE
    too_long = ", ".join(scene.id for scene in scenes if is_too_long(scene))
    steps = (
        (not scenes, "Write the scenes with set_storyboard."),
        (
            any(scene.voice.state is not done for scene in scenes),
            "Record the narration with generate_voice.",
        ),
        (
            bool(too_long),
            f"Shorten or split these scenes, their narration is too long: {too_long}.",
        ),
        (
            any(scene.image.state is not done for scene in scenes),
            "Render the missing keyframes: estimate_cost, then render_keyframes.",
        ),
        (
            any(scene.image.review is not Review.APPROVED for scene in scenes),
            "Show the keyframes to the user with view_keyframes, then record their decision.",
        ),
        (
            any(scene.video.state is not done for scene in scenes),
            "Render the clips: estimate_cost, then render_videos.",
        ),
        (project.export.state is not done, "Assemble the video with assemble_short."),
    )
    finished = "Finished. Give the user the path of the exported file."
    return next((step for needed, step in steps if needed), finished)


def _problem(scene: Scene) -> str | None:
    if is_too_long(scene):
        return f"Too long for one clip. The limit is {longest_scene_seconds(scene):.1f} s."
    errors = [asset.error for asset in (scene.voice, scene.image, scene.video) if asset.error]
    return errors[0] if errors else None


class Mesh3DView(BaseModel):
    id: str
    version: str
    title: str
    mode: str
    resolved_model: str
    sculpt_hd: bool
    views: dict[str, str]
    mesh_state: AssetState
    mesh_file: str | None
    print_ready: bool
    stl_file: str | None
    threemf_file: str | None
    print_report: dict[str, object] | None
    next_step: str
    warnings: list[str]

    @classmethod
    def of(cls, loaded: LoadedMeshProject) -> "Mesh3DView":
        m, root = loaded.project, loaded.root
        if ViewSlot.FRONT not in m.views:
            step = "Add at least a front photo with add_3d_view."
        elif m.mesh.state is not AssetState.DONE:
            step = "Estimate cost with estimate_3d_model, then render_3d_model."
        elif m.mode.is_print and m.print_export.state is not AssetState.DONE:
            step = "Prepare Resin/FDM print files locally (0 CU) with prepare_3d_print."
        else:
            step = "Finished. Give the user the path of the GLB / STL / 3MF files."
        exp = m.print_export
        return cls(
            id=m.id,
            version=loaded.etag,
            title=m.title,
            mode=m.mode.value,
            resolved_model=m.resolved_model.value,
            sculpt_hd=m.sculpt_hd,
            views={slot.value: str(root / v.path) for slot, v in m.views.items()},
            mesh_state=m.mesh.state,
            mesh_file=str(root / m.mesh.path) if m.mesh.path else None,
            print_ready=exp.state is AssetState.DONE,
            stl_file=str(root / exp.stl_path) if exp.stl_path else None,
            threemf_file=str(root / exp.threemf_path) if exp.threemf_path else None,
            print_report=exp.report.model_dump() if exp.report else None,
            next_step=step,
            warnings=loaded.warnings,
        )


class MeshCostView(BaseModel):
    quote_id: str
    gpu: str
    model: str
    mode: str
    view_count: int
    minutes: float
    units: float
    units_per_hour: float
    suggested_max_units: float
    basis: str
    simulated: bool
    notes: list[str]

    @classmethod
    def of(cls, quote: MeshQuote) -> "MeshCostView":
        est = quote.estimate
        return cls(
            quote_id=quote.id,
            gpu=quote.gpu.value,
            model=quote.model.value,
            mode=quote.mode.value,
            view_count=quote.view_count,
            minutes=est.minutes,
            units=est.units,
            units_per_hour=est.units_per_hour,
            suggested_max_units=quote.suggested_max_units,
            basis="earlier sessions of this user" if est.measured else "reference values",
            simulated=est.simulated,
            notes=list(est.notes),
        )
