"""The tools offered to assistants such as Claude Code and Antigravity."""

import functools
import io
import time
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.elicitation import ElicitationResult
from mcp.server.mcpserver import Context, Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import Elicit, Resolve
from mcp_types import ToolAnnotations
from PIL import Image as Picture
from pydantic import Field
from studio_core.compute.base import Gpu
from studio_core.errors import NotReadyError, StudioError
from studio_core.mesh_schema import MeshProjectSettings, PrintConfig
from studio_core.models import (
    ImageModelChoice,
    MeshModelChoice,
    MeshOutputMode,
    PrintBasePreset,
    PrintScalePreset,
    ViewSlot,
)
from studio_core.presets import PRESETS
from studio_core.schema import (
    AssetState,
    CaptionStyle,
    Language,
    PresetId,
    ProjectSettings,
    Review,
    SceneDraft,
    Text,
    Title,
)
from studio_pipeline.background import Launcher, Request, Work, begin
from studio_pipeline.jobs import Job, JobState
from studio_pipeline.mesh_pipeline import MeshQuote
from studio_pipeline.production import ProductionState, VideoQuote
from studio_pipeline.quotes import DEFAULT_MAX_MINUTES, Approval, Quote, RenderKind
from studio_pipeline.studio import Studio

from studio_mcp.confirm import Decision, Questions
from studio_mcp.views import (
    CostView,
    JobView,
    Mesh3DView,
    MeshCostView,
    ProjectView,
    VideoCostView,
    VideoView,
)

_MAX_WAIT_SECONDS = 50
"""Below the request timeout of common clients."""
_POLL_SECONDS = 0.2

_PREVIEW_SIZE = (432, 768)

_PRESET_LIST = "\n".join(
    f"- {preset_id}: {preset.summary}" for preset_id, preset in PRESETS.items()
)
INSTRUCTIONS = f"""\
Unspent Studio turns a subject into a captioned vertical video (1080x1920), and turns 1-4 photos \
into 3D models or 3D-printable miniatures (Resin MSLA or FDM STL/3MF). You write the script; \
the user's machine records, assembles, and prepares 3D print files locally (0 CU); Google Colab \
renders pictures, clips and 3D meshes, which spends the user's compute units.

When the user asks for a video: create_project, set_storyboard, estimate_video, tell them the cost \
and what the video says, and once they agree, make_video. It does everything else in the \
background, up to the MP4. Tell the user they can close this conversation meanwhile, and follow it \
with video_status. It uses the pictures without showing them first.

When the user asks for a 3D model or D&D miniature: create_3d_model (choose standard, print-resin \
or print-fdm), add_3d_view (1 to 4 photos: front, left, back, right), update_3d_settings if \
needed, estimate_3d_model, tell the user the cost, and once they agree, render_3d_model. Follow it \
with get_3d_status. Changing scale, D&D base, Resin/FDM mode or nozzle afterwards is instant and \
free (0 CU) via update_3d_settings + prepare_3d_print.

Step by step, only when the user wants to choose the pictures before the clips are paid for: \
generate_voice, estimate_cost, render_keyframes, view_keyframes, approve_keyframes, estimate_cost, \
render_videos, assemble_short. get_project always tells the next step.

To redo a scene of a finished video: view_keyframes with every_picture, reject its picture with \
approve_keyframes or change its text with set_storyboard, then estimate_video and make_video. \
Only what changed is paid for.

Writing: a 35 second short is about 8 scenes of 8 to 12 spoken words. Open with a hook. Describe \
one clear subject per image_prompt, and what moves in motion_prompt. The preset adds the visual \
style, so do not repeat it. Presets:
{_PRESET_LIST}

Rules: show the user every estimate before spending. Never agree for them. Work runs in the \
background, even after this client is closed: only cancel stops it. Every machine is released at \
the end. Follow a single step with get_status or get_3d_status.
"""

_READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
_LOCAL = ToolAnnotations(destructive_hint=False, open_world_hint=False)
_SPENDS = ToolAnnotations(destructive_hint=True, open_world_hint=True)

QuoteId = Annotated[str, Field(description="From estimate_cost. Void as soon as the work changes.")]
MaxUnits = Annotated[
    float, Field(gt=0, description="The machine stops at this many units, whatever happens.")
]
Keyframes = Annotated[
    dict[str, str], Field(description="Scene id to the keyframe value given by view_keyframes.")
]
UserConfirmed = Annotated[
    bool,
    Field(description="True only if the user explicitly agreed to this, in this conversation."),
]


def _explained[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    """Pass expected errors to the assistant, with their hint."""

    @functools.wraps(function)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return function(*args, **kwargs)
        except StudioError as error:
            raise ToolError(str(error)) from error

    return wrapper


def create_server(studio: Studio, launcher: Launcher | None = None) -> MCPServer:
    """The caller owns `studio` and closes it when the server stops.

    Without a `launcher`, the work runs in this process and ends with it.
    """
    launch = launcher or functools.partial(begin, studio)
    server = MCPServer("Unspent Studio", instructions=INSTRUCTIONS, log_level="WARNING")
    _add_project_tools(server, studio)
    questions = Questions()
    _add_review_tools(server, studio, questions)
    _add_video_tools(server, studio, questions, launch)
    _add_render_tools(server, studio, questions, launch)
    _add_job_tools(server, studio, launch)
    _add_mesh3d_tools(server, studio, questions, launch)
    return server


def _add_project_tools(server: MCPServer, studio: Studio) -> None:
    @server.tool(annotations=_LOCAL)
    @_explained
    def create_project(
        title: Title,
        topic: Text = "",
        language: Language = Language.ENGLISH,
        preset: PresetId = PresetId.CINEMATIC,
    ) -> ProjectView:
        """Create an empty project."""
        return ProjectView.of(
            studio.create_project(title, topic=topic, language=language, preset=preset)
        )

    @server.tool(annotations=_READ_ONLY)
    @_explained
    def list_projects() -> list[str]:
        """List the ids of existing projects."""
        return studio.store.ids()

    @server.tool(annotations=_READ_ONLY)
    @_explained
    def get_project(project_id: str) -> ProjectView:
        """Read the storyboard, the state of every scene and the next step."""
        return ProjectView.of(studio.store.load(project_id))

    @server.tool(annotations=_LOCAL)
    @_explained
    def set_storyboard(project_id: str, version: str, scenes: list[SceneDraft]) -> ProjectView:
        """Replace the scene list. `version` comes from get_project.

        Send every scene, in order. Keep the id of existing scenes: only what changed is made
        again. Changing an image_prompt discards that keyframe, its approval and its clip.
        """
        return ProjectView.of(studio.edit(project_id, version, scenes=scenes))

    @server.tool(annotations=_LOCAL)
    @_explained
    def update_settings(
        project_id: str,
        version: str,
        *,
        preset: PresetId | None = None,
        image_model: ImageModelChoice | None = None,
        language: Language | None = None,
        captions: CaptionStyle | None = None,
        voice: str | None = None,
        speed: Annotated[float | None, Field(ge=0.7, le=1.4)] = None,
    ) -> ProjectView:
        """Change the look, picture model, language, captions or voice.

        Leave out what stays the same. The recommended picture model follows the look: change it
        only when the user asks. A new look or model discards the keyframes and their clips.

        A wrong voice id returns the list of voices available for the language.
        """
        settings = ProjectSettings(
            preset=preset, image_model=image_model, language=language, captions=captions
        )
        if voice is not None or speed is not None:
            current = studio.store.load(project_id).project.voice
            settings.voice = studio.adjust_voice(current, voice, speed)
        return ProjectView.of(studio.edit(project_id, version, settings=settings))


def _add_review_tools(server: MCPServer, studio: Studio, questions: Questions) -> None:
    @server.tool(annotations=_READ_ONLY, structured_output=False)
    @_explained
    def view_keyframes(project_id: str, *, every_picture: bool = False) -> list[str | Image]:
        """Return the keyframes waiting for a decision, with their files to show the user.

        With `every_picture`, those already approved too.
        """
        loaded = studio.store.load(project_id)
        content: list[str | Image] = []
        for scene in loaded.project.scenes:
            waiting = every_picture or scene.image.review is Review.PENDING
            if scene.image.state is AssetState.DONE and scene.image.path and waiting:
                path = loaded.root / scene.image.path
                caption = f"{scene.id}: {scene.image_prompt}\n{path}"
                content += [f"{caption}\nkeyframe: {scene.image.fingerprint}", _preview(path)]
        if not content:
            raise NotReadyError("No keyframe is waiting for a decision.")
        return content

    @_explained
    def confirm_review(
        context: Context,
        project_id: str,
        approve: Keyframes,
        reject: Keyframes,
        user_confirmed: bool,
    ) -> Decision | Elicit[Decision]:
        question = (
            f"Keyframes of '{project_id}'. Approve: {', '.join(approve) or 'none'}. "
            f"Reject: {', '.join(reject) or 'none'}. Did you look at them, and is this your choice?"
        )
        subject = f"review {project_id}"
        return questions.ask(context, subject, question, user_confirmed=user_confirmed)

    @server.tool(annotations=_LOCAL)
    @_explained
    def approve_keyframes(
        project_id: str,
        approve: Keyframes,
        reject: Keyframes,
        decision: Annotated[ElicitationResult[Decision], Resolve(confirm_review)],
        user_confirmed: UserConfirmed = False,
    ) -> ProjectView:
        """Record the user's decision on the keyframes they saw.

        Only approved keyframes become clips. A rejected one is rendered again with a new seed.
        This is the user's decision, never yours.
        """
        del user_confirmed
        questions.require_yes(f"review {project_id}", decision)
        studio.review_keyframes(project_id, approve, Review.APPROVED)
        return ProjectView.of(studio.review_keyframes(project_id, reject, Review.REJECTED))


def _add_video_tools(
    server: MCPServer, studio: Studio, questions: Questions, launch: Launcher
) -> None:
    @server.tool(annotations=_READ_ONLY)
    @_explained
    def estimate_video(
        project_id: str, clips_gpu: Literal["L4", "A100"] | None = None
    ) -> VideoCostView:
        """Estimate everything left to do for this video. Spends nothing.

        Clips are sharper on an A100 (720x1280) and cheaper on an L4 (480x832).
        """
        return VideoCostView.of(
            studio.quote_video(project_id, Gpu(clips_gpu) if clips_gpu else None)
        )

    @_explained
    def confirm_video(
        context: Context, project_id: str, quote_id: str, max_units: float, user_confirmed: bool
    ) -> Decision | Elicit[Decision]:
        quote = _current_video_quote(studio, project_id, quote_id)
        spent = "simulated, nothing is spent" if quote.simulated else "from your Colab balance"
        fallback = ", or an L4 at a lower resolution" if quote.clips_gpu is Gpu.A100 else ""
        question = (
            f"Make the video '{project_id}' (about {quote.seconds:.0f} s): {quote.pictures} "
            f"pictures and {quote.clips} clips, clips on an {quote.clips_gpu}{fallback}. About "
            f"{quote.minutes:g} minutes of GPU and {quote.units:g} units ({spent}), "
            f"{max_units:g} units at most. It runs in the background, and the pictures are used "
            "without asking you again. Start?"
        )
        subject = f"video {project_id}"
        return questions.ask(context, subject, question, user_confirmed=user_confirmed)

    @server.tool(annotations=_SPENDS)
    @_explained
    def make_video(
        project_id: str,
        quote_id: Annotated[str, Field(description="From estimate_video.")],
        max_units: Annotated[
            float, Field(gt=0, description="For the whole video, retries included.")
        ],
        decision: Annotated[ElicitationResult[Decision], Resolve(confirm_video)],
        user_confirmed: UserConfirmed = False,
    ) -> VideoView:
        """Do everything that is left, up to the MP4. Spends compute units. Returns at once.

        The pictures become clips without being shown to the user first: tell them so. If they want
        to choose, use render_keyframes and approve_keyframes instead.

        It goes on when this client is closed. Call it again after a failure: finished files are
        kept. If Colab has no GPU, it tries again every 10 minutes for an hour.
        """
        del user_confirmed
        questions.require_yes(f"video {project_id}", decision)
        quote = _current_video_quote(studio, project_id, quote_id)
        approval = Approval(quote_id=quote.id, gpu=quote.clips_gpu, max_units=max_units)
        launch(Request(project_id=project_id, work=Work.VIDEO, approval=approval))
        return _video_view(studio, project_id)

    @server.tool(annotations=_READ_ONLY)
    @_explained
    def video_status(
        project_id: str,
        wait_seconds: Annotated[
            float, Field(ge=0, le=_MAX_WAIT_SECONDS, description="Return early if it ends.")
        ] = 0,
    ) -> VideoView:
        """Read the progress of make_video, and the path of the MP4 once it is done."""
        deadline = time.monotonic() + wait_seconds
        view = _video_view(studio, project_id)
        while view.state is ProductionState.RUNNING and time.monotonic() < deadline:
            time.sleep(_POLL_SECONDS)
            view = _video_view(studio, project_id)
        return view


def _add_render_tools(
    server: MCPServer, studio: Studio, questions: Questions, launch: Launcher
) -> None:
    @server.tool(annotations=_READ_ONLY)
    @_explained
    def estimate_cost(
        project_id: str, kind: RenderKind, gpu: Literal["L4", "A100"] | None = None
    ) -> CostView:
        """Estimate the time and compute units of the missing keyframes or clips. Spends nothing."""
        return CostView.of(studio.quote(project_id, kind, Gpu(gpu) if gpu else None))

    def confirm_cost(
        kind: RenderKind,
    ) -> Callable[..., Decision | Elicit[Decision]]:
        @_explained
        def confirm(
            context: Context, project_id: str, quote_id: str, max_units: float, user_confirmed: bool
        ) -> Decision | Elicit[Decision]:
            quote = _current_quote(studio, project_id, kind, quote_id)
            estimate = quote.estimate
            spent = "simulated, nothing is spent" if estimate.simulated else "from your balance"
            question = (
                f"Render {len(quote.scene_ids)} {kind.value} of '{project_id}' on a Colab "
                f"{quote.gpu}: about {estimate.minutes:g} minutes and {estimate.units:g} units "
                f"({spent}), stopping at {max_units:g} units or {DEFAULT_MAX_MINUTES:g} minutes "
                "at most. Start?"
            )
            subject = f"{kind.value} {project_id}"
            return questions.ask(context, subject, question, user_confirmed=user_confirmed)

        return confirm

    @server.tool(annotations=_SPENDS)
    @_explained
    def render_keyframes(
        project_id: str,
        quote_id: QuoteId,
        max_units: MaxUnits,
        decision: Annotated[
            ElicitationResult[Decision], Resolve(confirm_cost(RenderKind.KEYFRAMES))
        ],
        user_confirmed: UserConfirmed = False,
    ) -> JobView:
        """Render the missing keyframes on Colab. Spends compute units. Returns a job at once."""
        del user_confirmed
        questions.require_yes(f"{RenderKind.KEYFRAMES} {project_id}", decision)
        return _start(
            studio, launch, project_id, RenderKind.KEYFRAMES, quote_id=quote_id, max_units=max_units
        )

    @server.tool(annotations=_SPENDS)
    @_explained
    def render_videos(
        project_id: str,
        quote_id: QuoteId,
        max_units: MaxUnits,
        decision: Annotated[ElicitationResult[Decision], Resolve(confirm_cost(RenderKind.VIDEOS))],
        user_confirmed: UserConfirmed = False,
    ) -> JobView:
        """Render clips from approved keyframes on Colab. Spends compute units. Returns a job."""
        del user_confirmed
        questions.require_yes(f"{RenderKind.VIDEOS} {project_id}", decision)
        return _start(
            studio, launch, project_id, RenderKind.VIDEOS, quote_id=quote_id, max_units=max_units
        )


def _add_job_tools(server: MCPServer, studio: Studio, launch: Launcher) -> None:
    @server.tool(annotations=_LOCAL)
    @_explained
    def generate_voice(project_id: str) -> JobView:
        """Record the missing narration on the user's machine. Costs nothing. Returns a job."""
        return _launched(launch(Request(project_id=project_id, work=Work.VOICE)))

    @server.tool(annotations=_LOCAL)
    @_explained
    def assemble_short(project_id: str) -> JobView:
        """Assemble clips, narration, music and captions into one MP4, locally. Returns a job."""
        return _launched(launch(Request(project_id=project_id, work=Work.ASSEMBLE)))

    @server.tool(annotations=_READ_ONLY)
    @_explained
    def get_status(
        project_id: str,
        job_id: Annotated[str | None, Field(description="Default: the latest job.")] = None,
        wait_seconds: Annotated[
            float, Field(ge=0, le=_MAX_WAIT_SECONDS, description="Return early if the job ends.")
        ] = 0,
    ) -> JobView:
        """Read the progress of a job."""
        job = studio.job(project_id, job_id) if job_id else _latest_job(studio, project_id)
        deadline = time.monotonic() + wait_seconds
        while job.state is JobState.RUNNING and time.monotonic() < deadline:
            time.sleep(_POLL_SECONDS)
            job = studio.job(project_id, job.id)
        return JobView.of(job)

    @server.tool(annotations=_LOCAL)
    @_explained
    def cancel(
        project_id: str,
        job_id: Annotated[str | None, Field(description="Default: whatever is running.")] = None,
    ) -> str:
        """Stop a job or a whole video. Finished files are kept and the machine is released."""
        if job_id:
            studio.cancel(project_id, job_id)
        else:
            studio.cancel_everything(project_id)
        return "Stopping. Check with get_status or video_status that the machine is released."


def _preview(keyframe: Path) -> Image:
    """A small JPEG: eight full-size PNGs would fill the assistant's context."""
    picture = Picture.open(keyframe).convert("RGB")
    picture.thumbnail(_PREVIEW_SIZE)
    data = io.BytesIO()
    picture.save(data, "JPEG", quality=80)
    return Image(data=data.getvalue(), format="jpeg")


def _current_quote(studio: Studio, project_id: str, kind: RenderKind, quote_id: str) -> Quote:
    """The quote with this id, on whichever GPU it was made for, if it still matches the work."""
    for gpu in Gpu:
        quote = studio.quote(project_id, kind, gpu)
        if quote.id == quote_id:
            return quote
    raise NotReadyError(
        "This estimate does not match the work any more. Nothing was started.",
        hint="Call estimate_cost again and show the new estimate to the user.",
    )


def _current_video_quote(studio: Studio, project_id: str, quote_id: str) -> VideoQuote:
    for gpu in Gpu:
        quote = studio.quote_video(project_id, gpu)
        if quote.id == quote_id:
            return quote
    raise NotReadyError(
        "This estimate does not match the work any more. Nothing was started.",
        hint="Call estimate_video again and show the new estimate to the user.",
    )


def _video_view(studio: Studio, project_id: str) -> VideoView:
    # Closes a job left behind by a crash, and releases its machine.
    jobs = studio.jobs(project_id)
    production = studio.production(project_id)
    if production is None:
        raise NotReadyError("make_video was not used for this project yet.")
    own = [job for job in jobs if job.started_at >= production.started_at]
    return VideoView.of(production, studio.store.load(project_id), own)


def _launched(job: Job | None) -> JobView:
    if job is None:
        raise NotReadyError("The job did not start.")
    return JobView.of(job)


def _start(
    studio: Studio,
    launch: Launcher,
    project_id: str,
    kind: RenderKind,
    *,
    quote_id: str,
    max_units: float,
) -> JobView:
    quote = _current_quote(studio, project_id, kind, quote_id)
    approval = Approval(quote_id=quote.id, gpu=quote.gpu, max_units=max_units)
    request = Request(project_id=project_id, work=Work.RENDER, kind=kind, approval=approval)
    return _launched(launch(request))


def _latest_job(studio: Studio, project_id: str) -> Job:
    jobs = studio.jobs(project_id)
    if not jobs:
        raise NotReadyError("Nothing has been started for this project yet.")
    return jobs[0]


def _current_mesh_quote(studio: Studio, model_id: str, quote_id: str) -> MeshQuote:
    for gpu in Gpu:
        quote = studio.quote_mesh(model_id, gpu)
        if quote.id == quote_id:
            return quote
    raise NotReadyError(
        "This 3D estimate does not match the model any more. Nothing was started.",
        hint="Call estimate_3d_model again and show the new estimate to the user.",
    )


def _add_mesh3d_tools(
    server: MCPServer, studio: Studio, questions: Questions, launch: Launcher
) -> None:
    _add_mesh3d_model_tools(server, studio)
    _add_mesh3d_render_tools(server, studio, questions, launch)


def _add_mesh3d_model_tools(server: MCPServer, studio: Studio) -> None:
    @server.tool(annotations=_LOCAL)
    @_explained
    def create_3d_model(
        title: Title,
        mode: MeshOutputMode = MeshOutputMode.PRINT_RESIN,
        model_choice: MeshModelChoice = MeshModelChoice.AUTO,
        sculpt_hd: bool = False,
    ) -> Mesh3DView:
        """Create a 3D model project (`standard`, `print-resin`, or `print-fdm`)."""
        return Mesh3DView.of(
            studio.create_mesh_project(
                title, mode=mode, model_choice=model_choice, sculpt_hd=sculpt_hd
            )
        )

    @server.tool(annotations=_READ_ONLY)
    @_explained
    def list_3d_models() -> list[str]:
        """List the ids of existing 3D models."""
        return studio.meshes.ids()

    @server.tool(annotations=_READ_ONLY)
    @_explained
    def get_3d_model(model_id: str) -> Mesh3DView:
        """Read a 3D model's photos, Resin/FDM settings, printability diagnostics and file paths."""
        return Mesh3DView.of(studio.meshes.load(model_id))

    @server.tool(annotations=_LOCAL)
    @_explained
    def add_3d_view(model_id: str, slot: ViewSlot, image_path: str) -> Mesh3DView:
        """Attach a local PNG/JPEG/WebP photo to `front`, `left`, `back`, or `right` (1-4 views)."""
        return Mesh3DView.of(studio.set_mesh_view(model_id, slot, Path(image_path)))

    @server.tool(annotations=_LOCAL)
    @_explained
    def update_3d_settings(
        model_id: str,
        version: str,
        *,
        mode: MeshOutputMode | None = None,
        model_choice: MeshModelChoice | None = None,
        sculpt_hd: bool | None = None,
        scale_preset: PrintScalePreset | None = None,
        height_mm: Annotated[float | None, Field(ge=10.0, le=300.0)] = None,
        base_preset: PrintBasePreset | None = None,
        nozzle_mm: Annotated[float | None, Field(ge=0.1, le=1.0)] = None,
    ) -> Mesh3DView:
        """Update 3D generation or local print settings (Resin/FDM, scale, D&D base, nozzle)."""
        cfg = studio.meshes.load(model_id).project.print_config
        updates: dict[str, object] = {}
        if scale_preset is not None:
            updates["scale_preset"] = scale_preset
        if height_mm is not None:
            updates["height_mm"] = height_mm
            if scale_preset is None:
                updates["scale_preset"] = PrintScalePreset.CUSTOM
        if base_preset is not None:
            updates["base_preset"] = base_preset
        if nozzle_mm is not None:
            updates["nozzle_mm"] = nozzle_mm
        new_print: PrintConfig | None = cfg.model_copy(update=updates) if updates else None
        return Mesh3DView.of(
            studio.edit_mesh_project(
                model_id,
                version,
                MeshProjectSettings(
                    mode=mode,
                    model_choice=model_choice,
                    sculpt_hd=sculpt_hd,
                    print_config=new_print,
                ),
            )
        )


def _add_mesh3d_render_tools(
    server: MCPServer, studio: Studio, questions: Questions, launch: Launcher
) -> None:
    @server.tool(annotations=_READ_ONLY)
    @_explained
    def estimate_3d_model(model_id: str, gpu: Literal["L4", "A100"] | None = None) -> MeshCostView:
        """Estimate time and Colab compute units for generating this 3D model. Spends nothing."""
        return MeshCostView.of(studio.quote_mesh(model_id, Gpu(gpu) if gpu else None))

    @_explained
    def confirm_mesh(
        context: Context, model_id: str, quote_id: str, max_units: float, user_confirmed: bool
    ) -> Decision | Elicit[Decision]:
        quote = _current_mesh_quote(studio, model_id, quote_id)
        est = quote.estimate
        spent = "simulated, nothing is spent" if est.simulated else "from your balance"
        question = (
            f"Generate 3D model '{model_id}' ({quote.model.value}, {quote.view_count} view(s)) "
            f"on a Colab {quote.gpu}: about {est.minutes:g} minutes and {est.units:g} units "
            f"({spent}), stopping at {max_units:g} units or {DEFAULT_MAX_MINUTES:g} minutes at "
            "most. Start?"
        )
        return questions.ask(context, f"mesh3d {model_id}", question, user_confirmed=user_confirmed)

    @server.tool(annotations=_SPENDS)
    @_explained
    def render_3d_model(
        model_id: str,
        quote_id: Annotated[str, Field(description="From estimate_3d_model.")],
        max_units: MaxUnits,
        decision: Annotated[ElicitationResult[Decision], Resolve(confirm_mesh)],
        user_confirmed: UserConfirmed = False,
    ) -> JobView:
        """Generate the 3D model on Colab (auto-exports STL/3MF in print modes). Returns a job."""
        del user_confirmed
        questions.require_yes(f"mesh3d {model_id}", decision)
        quote = _current_mesh_quote(studio, model_id, quote_id)
        approval = Approval(quote_id=quote.id, gpu=quote.gpu, max_units=max_units)
        return _launched(launch(Request(project_id=model_id, work=Work.MESH3D, approval=approval)))

    @server.tool(annotations=_LOCAL)
    @_explained
    def prepare_3d_print(model_id: str) -> Mesh3DView:
        """Prepare or re-export Resin/FDM STL, 3MF and print diagnostics locally (0 CU)."""
        return Mesh3DView.of(studio.prepare_mesh_print(model_id))

    @server.tool(annotations=_READ_ONLY)
    @_explained
    def get_3d_status(
        model_id: str,
        job_id: Annotated[str | None, Field(description="Default: the latest 3D job.")] = None,
        wait_seconds: Annotated[
            float, Field(ge=0, le=_MAX_WAIT_SECONDS, description="Return early if the job ends.")
        ] = 0,
    ) -> JobView:
        """Read the progress of a 3D generation job."""
        if job_id:
            job = studio.mesh_job(model_id, job_id)
        else:
            jobs = studio.mesh_jobs(model_id)
            if not jobs:
                raise NotReadyError("No 3D render has been started for this model yet.")
            job = jobs[0]
        deadline = time.monotonic() + wait_seconds
        while job.state is JobState.RUNNING and time.monotonic() < deadline:
            time.sleep(_POLL_SECONDS)
            job = studio.mesh_job(model_id, job.id)
        return JobView.of(job)
