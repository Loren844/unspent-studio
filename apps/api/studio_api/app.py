"""The FastAPI application."""

import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Annotated

import anyio
from fastapi import APIRouter, FastAPI, Form, Request, Response, UploadFile, WebSocket
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.websockets import WebSocketDisconnect
from studio_core.errors import (
    ApprovalError,
    ConflictError,
    NotFoundError,
    NotReadyError,
    StudioError,
)
from studio_core.mesh_schema import MeshProject
from studio_core.models import ViewSlot
from studio_core.schema import AssetState, Language, Project, Review
from studio_pipeline.jobs import Job
from studio_pipeline.production import Production
from studio_pipeline.quotes import Approval
from studio_pipeline.studio import Studio

from studio_api.events import watch
from studio_api.guard import LoopbackOnly
from studio_api.views import (
    AssistantServer,
    Catalogue,
    ClonedVoiceView,
    ComputeView,
    ErrorView,
    MeshProjectEdit,
    MeshProjectSummary,
    MeshProjectView,
    MeshQuoteRequest,
    MeshQuoteView,
    MeshRenderRequest,
    NewMeshProject,
    NewProject,
    ProjectEdit,
    ProjectSummary,
    ProjectView,
    QuoteRequest,
    QuoteView,
    RenderRequest,
    ReviewRequest,
    VoicePreview,
)

WEB_BUILD = Path(__file__).resolve().parents[2] / "web" / "out"
_MEDIA_FOLDERS = ("assets", "exports", "music")
_MESH_MEDIA_FOLDERS = ("inputs", "outputs")
_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
    ".glb": "model/gltf-binary",
    ".stl": "model/stl",
    ".3mf": "model/3mf",
}
"""Any other file is only offered as a download. A project received from someone else could hold a
page or an SVG, and a browser would run its scripts with full access to the studio."""
_MAX_UPLOAD_BYTES = 50 * 1024 * 1024
_STATUS_CODES: tuple[tuple[type[StudioError], int], ...] = (
    (NotFoundError, 404),
    (ConflictError, 409),
    (NotReadyError, 409),
    (ApprovalError, 403),
)


def create_app(studio: Studio, web_build: Path = WEB_BUILD) -> FastAPI:
    """The caller owns `studio` and closes it once the server has stopped."""
    app = FastAPI(
        title="Unspent Studio",
        responses={status: {"model": ErrorView} for status in (400, 403, 404, 409)},
    )
    app.add_middleware(LoopbackOnly)
    app.add_exception_handler(StudioError, _error_response)
    app.include_router(_projects(studio), prefix="/api")
    app.include_router(_jobs(studio), prefix="/api")
    app.include_router(_models3d(studio), prefix="/api")
    app.include_router(_voices(studio), prefix="/api")
    app.include_router(_system(studio), prefix="/api")
    if web_build.is_dir():
        app.mount("/", StaticFiles(directory=web_build, html=True))
    return app


def _error_response(_: Request, error: Exception) -> Response:
    if not isinstance(error, StudioError):
        raise error
    status = next((code for kind, code in _STATUS_CODES if isinstance(error, kind)), 400)
    view = ErrorView(code=type(error).__name__, message=error.message, hint=error.hint)
    return JSONResponse(view.model_dump(), status_code=status)


def _summary(project: Project) -> ProjectSummary:
    done = AssetState.DONE
    covers = [scene.image.path for scene in project.scenes if scene.image.state is done]
    return ProjectSummary(
        id=project.id,
        title=project.title,
        preset=project.preset,
        language=project.language,
        updated_at=project.updated_at,
        scene_count=len(project.scenes),
        clips_done=sum(scene.video.state is done for scene in project.scenes),
        exported=project.export.state is done,
        cover=covers[0] if covers else None,
    )


def _projects(studio: Studio) -> APIRouter:
    router = APIRouter(prefix="/projects", tags=["projects"])

    @router.get("")
    def list_projects() -> list[ProjectSummary]:
        projects = [studio.store.load(project_id).project for project_id in studio.store.ids()]
        return [_summary(p) for p in sorted(projects, key=lambda p: p.updated_at, reverse=True)]

    @router.post("", status_code=201)
    def create_project(body: NewProject) -> ProjectView:
        return ProjectView.of(
            studio.create_project(
                body.title, topic=body.topic, language=body.language, preset=body.preset
            )
        )

    @router.get("/{project_id}")
    def get_project(project_id: str) -> ProjectView:
        return ProjectView.of(studio.store.load(project_id))

    @router.patch("/{project_id}")
    def edit_project(project_id: str, body: ProjectEdit) -> ProjectView:
        return ProjectView.of(
            studio.edit(project_id, body.etag, settings=body.settings, scenes=body.scenes)
        )

    @router.delete("/{project_id}", status_code=204)
    def delete_project(project_id: str) -> None:
        studio.delete_project(project_id)

    @router.post("/{project_id}/review")
    def review(project_id: str, body: ReviewRequest) -> ProjectView:
        decision = Review(body.decision)
        return ProjectView.of(studio.review_keyframes(project_id, body.keyframes, decision))

    @router.put("/{project_id}/music")
    def set_music(
        project_id: str, file: UploadFile, gain_db: Annotated[float, Form()] = -20
    ) -> ProjectView:
        with tempfile.TemporaryDirectory(prefix="studio-") as work:
            studio.set_music(project_id, _receive(file, Path(work)), gain_db)
        return ProjectView.of(studio.store.load(project_id))

    @router.delete("/{project_id}/music")
    def remove_music(project_id: str) -> ProjectView:
        studio.set_music(project_id, None)
        return ProjectView.of(studio.store.load(project_id))

    @router.get("/{project_id}/files/{path:path}")
    def get_file(project_id: str, path: str) -> FileResponse:
        folder = studio.store.folder(project_id).resolve()
        # Resolve first: the checks must see where `..` and symbolic links really lead.
        file = (folder / path).resolve()
        is_media = any(file.is_relative_to(folder / name) for name in _MEDIA_FOLDERS)
        if not is_media or not file.is_file():
            raise NotFoundError(f"There is no file '{path}' in this project.")
        return FileResponse(
            file,
            media_type=_MEDIA_TYPES.get(file.suffix.lower(), "application/octet-stream"),
            headers={
                # Names contain a hash, so the content behind a URL never changes.
                "Cache-Control": "private, max-age=31536000, immutable",
                "X-Content-Type-Options": "nosniff",
            },
        )

    return router


def _jobs(studio: Studio) -> APIRouter:
    router = APIRouter(prefix="/projects/{project_id}", tags=["jobs"])

    @router.get("/jobs")
    def list_jobs(project_id: str) -> list[Job]:
        return studio.jobs(project_id)

    @router.post("/jobs/{job_id}/cancel", status_code=202)
    def cancel(project_id: str, job_id: str) -> Job:
        return studio.cancel(project_id, job_id)

    @router.get("/video")
    def get_video(project_id: str) -> Production | None:
        """The latest video made in one go, usually by an assistant."""
        return studio.production(project_id)

    @router.post("/video/cancel", status_code=202)
    def cancel_video(project_id: str) -> None:
        studio.cancel_everything(project_id)

    @router.post("/voice", status_code=202)
    def generate_voice(project_id: str) -> Job:
        return studio.start_voice(project_id)

    @router.post("/quote")
    def quote(project_id: str, body: QuoteRequest) -> QuoteView:
        return QuoteView.of(studio.quote(project_id, body.kind, body.gpu))

    @router.post("/render", status_code=202)
    def render(project_id: str, body: RenderRequest) -> Job:
        approval = Approval(
            quote_id=body.quote_id,
            gpu=body.gpu,
            max_units=body.max_units,
            max_minutes=body.max_minutes,
            allow_fallback=body.allow_fallback,
        )
        return studio.start_render(project_id, body.kind, approval)

    @router.post("/assemble", status_code=202)
    def assemble(project_id: str) -> Job:
        return studio.start_assembly(project_id)

    return router


def _mesh_summary(project: MeshProject) -> MeshProjectSummary:
    done = AssetState.DONE
    front = project.views.get(ViewSlot.FRONT)
    first_view = front or next(iter(project.views.values()), None)
    return MeshProjectSummary(
        id=project.id,
        title=project.title,
        mode=project.mode,
        resolved_model=project.resolved_model,
        view_count=len(project.views),
        mesh_done=project.mesh.state is done,
        print_ready=project.print_export.state is done,
        updated_at=project.updated_at,
        cover=first_view.path if first_view else None,
    )


def _models3d(studio: Studio) -> APIRouter:
    router = APIRouter(prefix="/models3d", tags=["models3d"])

    @router.get("")
    def list_models() -> list[MeshProjectSummary]:
        models = [studio.meshes.load(model_id).project for model_id in studio.meshes.ids()]
        return [_mesh_summary(m) for m in sorted(models, key=lambda m: m.updated_at, reverse=True)]

    @router.post("", status_code=201)
    def create_model(body: NewMeshProject) -> MeshProjectView:
        return MeshProjectView.of(
            studio.create_mesh_project(
                body.title,
                mode=body.mode,
                model_choice=body.model_choice,
                sculpt_hd=body.sculpt_hd,
            )
        )

    @router.get("/{model_id}")
    def get_model(model_id: str) -> MeshProjectView:
        return MeshProjectView.of(studio.meshes.load(model_id))

    @router.patch("/{model_id}")
    def edit_model(model_id: str, body: MeshProjectEdit) -> MeshProjectView:
        return MeshProjectView.of(studio.edit_mesh_project(model_id, body.etag, body.settings))

    @router.delete("/{model_id}", status_code=204)
    def delete_model(model_id: str) -> None:
        studio.delete_mesh_project(model_id)

    @router.put("/{model_id}/views/{slot}")
    def upload_view(model_id: str, slot: ViewSlot, file: UploadFile) -> MeshProjectView:
        with tempfile.TemporaryDirectory(prefix="studio-") as work:
            loaded = studio.set_mesh_view(model_id, slot, _receive(file, Path(work)))
        return MeshProjectView.of(loaded)

    @router.delete("/{model_id}/views/{slot}")
    def remove_view(model_id: str, slot: ViewSlot) -> MeshProjectView:
        return MeshProjectView.of(studio.set_mesh_view(model_id, slot, None))

    @router.post("/{model_id}/quote")
    def quote_model(model_id: str, body: MeshQuoteRequest) -> MeshQuoteView:
        return MeshQuoteView.of(studio.quote_mesh(model_id, body.gpu))

    @router.post("/{model_id}/render", status_code=202)
    def render_model(model_id: str, body: MeshRenderRequest) -> Job:
        approval = Approval(
            quote_id=body.quote_id,
            gpu=body.gpu,
            max_units=body.max_units,
            max_minutes=body.max_minutes,
            allow_fallback=body.allow_fallback,
        )
        return studio.start_mesh_render(model_id, approval)

    @router.post("/{model_id}/print-prep")
    def prepare_print(model_id: str) -> MeshProjectView:
        """Prepare or re-export STL/3MF/GLB and Resin/FDM diagnostics locally (0 CU)."""
        return MeshProjectView.of(studio.prepare_mesh_print(model_id))

    @router.get("/{model_id}/jobs")
    def list_model_jobs(model_id: str) -> list[Job]:
        return studio.mesh_jobs(model_id)

    @router.post("/{model_id}/jobs/{job_id}/cancel", status_code=202)
    def cancel_model_job(model_id: str, job_id: str) -> Job:
        return studio.cancel_mesh_job(model_id, job_id)

    @router.get("/{model_id}/files/{path:path}")
    def get_model_file(model_id: str, path: str) -> FileResponse:
        folder = studio.meshes.folder(model_id).resolve()
        file = (folder / path).resolve()
        is_allowed = any(file.is_relative_to(folder / name) for name in _MESH_MEDIA_FOLDERS)
        if not is_allowed or not file.is_file():
            raise NotFoundError(f"There is no file '{path}' in this 3D model.")
        return FileResponse(
            file,
            media_type=_MEDIA_TYPES.get(file.suffix.lower(), "application/octet-stream"),
            headers={
                "Cache-Control": "private, max-age=31536000, immutable",
                "X-Content-Type-Options": "nosniff",
            },
        )

    return router


def _voices(studio: Studio) -> APIRouter:
    router = APIRouter(prefix="/voices", tags=["voices"])

    @router.post("/preview", response_class=FileResponse)
    def preview(body: VoicePreview) -> FileResponse:
        work = tempfile.TemporaryDirectory(prefix="studio-")
        try:
            output = Path(work.name) / "preview.wav"
            studio.preview_voice(body.text, body.language, body.voice, output)
        except BaseException:
            work.cleanup()
            raise
        return FileResponse(output, media_type="audio/wav", background=BackgroundTask(work.cleanup))

    @router.get("/clones")
    def list_clones() -> list[ClonedVoiceView]:
        return [ClonedVoiceView.of(voice) for voice in studio.voices.list()]

    @router.post("/clones", status_code=201)
    def add_clone(
        file: UploadFile,
        name: Annotated[str, Form()],
        language: Annotated[Language, Form()],
        consent: Annotated[bool, Form()],
        transcript: Annotated[str, Form()] = "",
    ) -> ClonedVoiceView:
        with tempfile.TemporaryDirectory(prefix="studio-") as work:
            voice = studio.add_voice(
                _receive(file, Path(work)),
                name=name,
                language=language,
                transcript=transcript,
                consent=consent,
            )
        return ClonedVoiceView.of(voice)

    @router.delete("/clones/{voice_id}", status_code=204)
    def remove_clone(voice_id: str) -> None:
        studio.voices.remove(voice_id)

    return router


def _system(studio: Studio) -> APIRouter:
    router = APIRouter(tags=["system"])

    @router.get("/catalogue")
    def catalogue() -> Catalogue:
        return Catalogue.build()

    @router.get("/assistant")
    def assistant() -> AssistantServer:
        return AssistantServer.build()

    @router.get("/compute")
    def compute() -> ComputeView:
        account = studio.account()
        return ComputeView(
            provider=studio.provider.name,
            simulated=studio.provider.simulated,
            account=account,
            capacities=studio.capacities(account),
        )

    @router.post("/compute/stop")
    def stop_compute() -> ComputeView:
        studio.stop_compute()
        return compute()

    @router.websocket("/events")
    async def events(socket: WebSocket) -> None:
        await socket.accept()
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(_send_events, studio, socket)
            # Without this, a closed tab would go unnoticed until the next change.
            await _until_closed(socket)
            tasks.cancel_scope.cancel()

    return router


async def _until_closed(socket: WebSocket) -> None:
    with suppress(WebSocketDisconnect):
        while True:
            await socket.receive_text()


async def _send_events(studio: Studio, socket: WebSocket) -> None:
    with suppress(WebSocketDisconnect):
        async for event in watch(studio):
            await socket.send_json(event.model_dump(mode="json"))


def _receive(upload: UploadFile, folder: Path) -> Path:
    """Save an uploaded file under a safe name, keeping only its extension."""
    if upload.size is None or upload.size > _MAX_UPLOAD_BYTES:
        raise StudioError("The file is larger than 50 MB.")
    extension = Path(upload.filename or "").suffix.lower()
    path = folder / f"upload{extension if extension[1:].isalnum() else ''}"
    with path.open("wb") as file:
        while chunk := upload.file.read(1 << 20):
            file.write(chunk)
    return path
