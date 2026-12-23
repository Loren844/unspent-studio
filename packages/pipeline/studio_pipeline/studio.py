"""The studio's use cases. The CLI, the API and the MCP server are thin layers over this class."""

import logging
import shutil
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock, Timeout
from studio_assembler.timing import Transcriber, transcribe
from studio_core.compute.base import Account, ComputeProvider, Gpu
from studio_core.errors import NotReadyError, StudioError
from studio_core.media import probe
from studio_core.presets import PRESETS
from studio_core.rules import (
    apply_settings,
    apply_storyboard,
    release_interrupted,
    review_keyframe,
)
from studio_core.schema import (
    Language,
    Music,
    PresetId,
    Project,
    ProjectSettings,
    Review,
    SceneDraft,
    VoiceConfig,
)
from studio_core.store import LoadedProject, ProjectStore
from studio_voice.catalog import voices_for
from studio_voice.library import VoiceLibrary

from studio_pipeline.jobs import (
    Job,
    JobContext,
    JobFiles,
    JobKind,
    JobState,
    JobThread,
    new_job,
)
from studio_pipeline.local_steps import (
    VoiceEngines,
    assemble_short,
    check_assembly,
    check_narration,
    record_narration,
)
from studio_pipeline.quotes import (
    Approval,
    Quote,
    RenderKind,
    build_tasks,
    check_approval,
    default_gpu,
    make_quote,
    require_tasks,
)
from studio_pipeline.render import RenderBatch
from studio_pipeline.settings import Settings

logger = logging.getLogger(__name__)


class Studio:
    def __init__(
        self,
        settings: Settings,
        provider: ComputeProvider,
        engines: VoiceEngines,
        *,
        transcriber: Transcriber = transcribe,
        poll_seconds: float = 1.0,
    ) -> None:
        self.settings = settings
        self.provider = provider
        self.store = ProjectStore(settings.projects)
        self.voices = VoiceLibrary(settings.voices)
        self._engines = engines
        self._transcriber = transcriber
        self._poll_seconds = poll_seconds
        self._threads: dict[str, JobThread] = {}
        self._start_lock = threading.Lock()

    # Projects

    def create_project(
        self,
        title: str,
        *,
        topic: str = "",
        language: Language = Language.ENGLISH,
        preset: PresetId = PresetId.CINEMATIC,
    ) -> LoadedProject:
        look = PRESETS[preset]
        # Preset voices are English. Other languages start with their first voice.
        voice = look.voice if language is Language.ENGLISH else voices_for(language)[0].id
        return self.store.create(
            lambda project_id: Project(
                id=project_id,
                title=title,
                topic=topic,
                language=language,
                preset=preset,
                voice=VoiceConfig(voice=voice),
                captions=look.captions,
            ),
            title=title,
        )

    def edit_settings(self, project_id: str, etag: str, settings: ProjectSettings) -> LoadedProject:
        return self.store.edit(project_id, etag, lambda project: apply_settings(project, settings))

    def set_storyboard(
        self, project_id: str, etag: str, drafts: Sequence[SceneDraft]
    ) -> LoadedProject:
        return self.store.edit(project_id, etag, lambda project: apply_storyboard(project, drafts))

    def review_keyframes(
        self, project_id: str, scene_ids: Sequence[str], decision: Review
    ) -> LoadedProject:
        def change(project: Project) -> None:
            for scene_id in scene_ids:
                review_keyframe(project, scene_id, decision)

        return self.store.update(project_id, change)

    def set_music(self, project_id: str, source: Path | None, gain_db: float = -20.0) -> None:
        """Copy a track the user has the rights to into the project, or remove it."""
        if source is None:
            self.store.update(project_id, lambda project: setattr(project, "music", None))
            return
        if probe(source).audio_codec is None:
            raise StudioError(f"{source.name} has no audio.")
        name = f"music/track{source.suffix.lower()}"
        target = self.store.folder(project_id) / name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(source, target)
        music = Music(path=name, gain_db=gain_db)
        self.store.update(project_id, lambda project: setattr(project, "music", music))

    # Compute

    def account(self) -> Account:
        return self.provider.account()

    def quote(self, project_id: str, kind: RenderKind, gpu: Gpu | None = None) -> Quote:
        loaded = self.store.load(project_id)
        tasks = build_tasks(loaded.project, loaded.root, kind)
        require_tasks(loaded.project, tasks, kind)
        return make_quote(self.provider, tasks, kind, gpu or default_gpu(tasks))

    def stop_compute(self) -> None:
        """Release a machine left behind by a process that died."""
        with self._compute_lock():
            self.provider.stop()

    # Jobs

    def start_voice(self, project_id: str) -> Job:
        scenes = check_narration(self.store.load(project_id).project)
        return self._launch(
            project_id,
            JobKind.VOICE,
            len(scenes),
            lambda context: record_narration(self.store, self._engines, context),
        )

    def start_render(self, project_id: str, kind: RenderKind, approval: Approval) -> Job:
        loaded = self.store.load(project_id)
        tasks = build_tasks(loaded.project, loaded.root, kind)
        require_tasks(loaded.project, tasks, kind)
        quote = make_quote(self.provider, tasks, kind, approval.gpu)
        limits = check_approval(quote, approval)

        def work(context: JobContext) -> str:
            with self._compute_lock():
                batch = RenderBatch(
                    self.store, self.provider, context, poll_seconds=self._poll_seconds
                )
                return batch.run(
                    tasks, approval.gpu, limits, allow_fallback=approval.allow_fallback
                )

        return self._launch(project_id, JobKind(kind.value), len(tasks), work)

    def start_assembly(self, project_id: str) -> Job:
        check_assembly(self.store.load(project_id).project)
        return self._launch(
            project_id,
            JobKind.ASSEMBLE,
            1,
            lambda context: assemble_short(self.store, self._transcriber, context),
        )

    def jobs(self, project_id: str) -> list[Job]:
        """Newest first. Jobs left behind by a dead process are closed on the way."""
        files = self._files(project_id)
        return [self._close_if_orphaned(files, job) for job in files.list()]

    def job(self, project_id: str, job_id: str) -> Job:
        files = self._files(project_id)
        return self._close_if_orphaned(files, files.get(job_id))

    def cancel(self, project_id: str, job_id: str) -> Job:
        """Ask a job to stop, whichever process runs it. The machine is released first."""
        job = self.job(project_id, job_id)
        if job.state is JobState.RUNNING:
            self._files(project_id).request_cancel(job_id)
        return job

    def wait(self, job: Job, timeout: float | None = None) -> bool:
        """Block until a job started here ends. False when `timeout` passes first."""
        thread = self._threads.get(job.id)
        return thread is None or thread.join(timeout)

    def close(self) -> None:
        """Cancel running jobs and wait until their machines are released."""
        for thread in self._threads.values():
            thread.cancel_if_running()
        for thread in self._threads.values():
            thread.join()
        for engine in self._engines.values():
            engine.close()

    def _launch(
        self, project_id: str, kind: JobKind, total: int, work: Callable[[JobContext], str]
    ) -> Job:
        with self._start_lock:
            running = next(
                (job for job in self.jobs(project_id) if job.state is JobState.RUNNING), None
            )
            if running is not None:
                raise NotReadyError(
                    f"A {running.kind.value} job is already running for this project.",
                    hint="Wait for it to finish or cancel it.",
                )
            job = new_job(project_id, kind, total)
            thread = JobThread(self._files(project_id), job, work, self._release_assets)
            self._threads[job.id] = thread
            thread.start()
            return job

    def _release_assets(self, job: Job) -> None:
        self.store.update(job.project_id, release_interrupted)

    def _files(self, project_id: str) -> JobFiles:
        return JobFiles(self.store.folder(project_id))

    def _close_if_orphaned(self, files: JobFiles, job: Job) -> Job:
        if job.state is not JobState.RUNNING or job.id in self._threads:
            return job
        lock = files.lock(job.id)
        try:
            lock.acquire(timeout=0)
        except Timeout:
            return job
        try:
            job = files.get(job.id)
            if job.state is not JobState.RUNNING:
                return job
            logger.warning("Job %s was interrupted; cleaning up", job.id)
            session = job.session
            if session is not None and not session.stopped:
                self.stop_compute()
                session = session.model_copy(update={"stopped": True})
            self._release_assets(job)
            closed = job.model_copy(
                update={
                    "state": JobState.INTERRUPTED,
                    "message": "Interrupted. Run the step again to continue where it stopped.",
                    "session": session,
                }
            )
            files.save(closed)
            files.clean(job.id)
            return closed
        finally:
            lock.release()

    @contextmanager
    def _compute_lock(self) -> Iterator[None]:
        """One machine at a time, across every project and process."""
        self.settings.projects.mkdir(parents=True, exist_ok=True)
        lock = FileLock(self.settings.projects / ".compute.lock")
        try:
            lock.acquire(timeout=0)
        except Timeout as error:
            raise NotReadyError(
                "Another project is using the machine.", hint="Wait for its batch to finish."
            ) from error
        try:
            yield
        finally:
            lock.release()
