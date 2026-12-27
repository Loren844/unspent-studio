"""Long-running jobs, stored as files so every process sees them.

A job runs in a thread of the process that started it. That process holds a lock on the job for as
long as it runs. A job that claims to run while its lock is free belongs to a dead process.
"""

import logging
import secrets
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from filelock import FileLock
from pydantic import AwareDatetime, ConfigDict, Field
from studio_core.compute.base import Gpu
from studio_core.errors import NotFoundError, NotReadyError, StudioError
from studio_core.schema import Model
from studio_core.store import write_atomic

from studio_pipeline.awake import kept_awake

logger = logging.getLogger(__name__)

_START_SECONDS = 1.0


class JobKind(StrEnum):
    VOICE = "voice"
    KEYFRAMES = "keyframes"
    VIDEOS = "videos"
    ASSEMBLE = "assemble"


class JobState(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class _Record(Model):
    """Read by every running process, some of which may be older than the one that wrote it."""

    model_config = ConfigDict(extra="ignore", validate_assignment=True)


class SessionReport(_Record):
    """What a compute session cost, and whether the machine is confirmed gone."""

    gpu: Gpu
    simulated: bool
    units_used: float = 0.0
    units_per_hour: float = 0.0
    max_units: float
    expected_minutes: float | None = None
    """From the request for a machine to its release."""
    stopped: bool = False


class Job(_Record):
    id: str
    project_id: str
    kind: JobKind
    state: JobState = JobState.RUNNING
    total: int
    completed: int = 0
    progress: float = 0.0
    message: str = "Starting"
    error: str | None = None
    session: SessionReport | None = None
    started_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    finished_at: AwareDatetime | None = None


class MachineBusyError(NotReadyError):
    """Another batch holds the machine."""


class JobCancelled(Exception):
    """Raised inside a job when someone asked to cancel it."""


class JobFiles:
    """The `jobs` folder of one project."""

    def __init__(self, project_folder: Path) -> None:
        self._folder = project_folder / "jobs"

    def save(self, job: Job) -> None:
        write_atomic(self._path(job.id), (job.model_dump_json(indent=2) + "\n").encode())

    def get(self, job_id: str) -> Job:
        path = self._path(job_id)
        if not job_id.isalnum() or not path.is_file():
            raise NotFoundError(f"There is no job '{job_id}' in this project.")
        return Job.model_validate_json(path.read_bytes())

    def list(self) -> list[Job]:
        """Newest first."""
        jobs = [Job.model_validate_json(p.read_bytes()) for p in self._folder.glob("*.json")]
        return sorted(jobs, key=lambda job: (job.started_at, job.id), reverse=True)

    def lock(self, job_id: str) -> FileLock:
        self._folder.mkdir(parents=True, exist_ok=True)
        # Taken by the job thread but released from wherever the job is being shut down.
        return FileLock(self._folder / f"{job_id}.lock", thread_local=False)

    def request_cancel(self, job_id: str) -> None:
        self._cancel_flag(job_id).touch()

    def cancel_requested(self, job_id: str) -> bool:
        return self._cancel_flag(job_id).exists()

    def clean(self, job_id: str) -> None:
        self._cancel_flag(job_id).unlink(missing_ok=True)

    def _path(self, job_id: str) -> Path:
        return self._folder / f"{job_id}.json"

    def _cancel_flag(self, job_id: str) -> Path:
        return self._folder / f"{job_id}.cancel"


class JobContext:
    """Handed to the running job to report progress and notice cancellation."""

    def __init__(self, files: JobFiles, job: Job) -> None:
        self._files = files
        self.job = job

    def report(
        self,
        message: str | None = None,
        *,
        progress: float | None = None,
        completed: int | None = None,
    ) -> None:
        changes: dict[str, object] = {}
        if message is not None:
            changes["message"] = message
        if progress is not None:
            changes["progress"] = round(progress, 3)
        if completed is not None:
            changes["completed"] = completed
        self.replace(**changes)

    def replace(self, **changes: object) -> None:
        updated = self.job.model_copy(update=changes)
        if updated != self.job:
            self.job = updated
            self._files.save(updated)

    def check_cancelled(self) -> None:
        if self._files.cancel_requested(self.job.id):
            raise JobCancelled


def new_job(project_id: str, kind: JobKind, total: int) -> Job:
    return Job(id=secrets.token_hex(5), project_id=project_id, kind=kind, total=total)


class JobThread:
    """Runs one job and guarantees that its file ends in a final state."""

    def __init__(
        self,
        files: JobFiles,
        job: Job,
        work: Callable[[JobContext], str],
        on_finish: Callable[[Job], None],
    ) -> None:
        self.job_id = job.id
        self._files = files
        self._context = JobContext(files, job)
        self._work = work
        self._on_finish = on_finish
        self._lock = files.lock(job.id)
        self._thread = threading.Thread(target=self._run, name=f"job-{job.id}")
        # Not `Thread.join`: in Python 3.12, a signal received while joining marks the thread as
        # finished. Ctrl+C would then exit without waiting for the machine to be released.
        self._ended = threading.Event()
        self.failure: Exception | None = None
        """Why it failed, for the code that decides whether to try again."""

    @property
    def job(self) -> Job:
        return self._context.job

    def start(self) -> None:
        self._lock.acquire()
        try:
            self._files.save(self._context.job)
            self._thread.start()
        except Exception:
            self._lock.release()
            self._ended.set()
            raise

    def cancel_if_running(self) -> None:
        if not self._ended.is_set():
            self._files.request_cancel(self.job_id)

    def join(self, timeout: float | None = None) -> bool:
        return self._ended.wait(timeout)

    def finish(self) -> None:
        """Wait for the end of the job, unless Ctrl+C came before it could even start."""
        while not self._ended.wait(_START_SECONDS):
            if self._thread.ident is None:
                return

    def _run(self) -> None:
        state, error = JobState.DONE, None
        message = ""
        try:
            with kept_awake():
                message = self._work(self._context)
        except JobCancelled:
            state, message = JobState.CANCELLED, "Cancelled. Finished files were kept."
        except Exception as failure:
            self.failure = failure
            state, message, error = JobState.FAILED, "Failed", str(failure)
            if not isinstance(failure, StudioError):
                logger.exception("Job %s crashed", self.job_id)
                error = f"Unexpected error: {failure!r}. See the log for details."
        try:
            self._on_finish(self._context.job)
        except Exception:
            logger.exception("Could not reset the unfinished files of job %s", self.job_id)
        try:
            self._context.replace(
                state=state, message=message, error=error, finished_at=datetime.now(UTC)
            )
            self._files.clean(self.job_id)
        finally:
            # A free lock lets any process close the job if its last state could not be written.
            self._lock.release()
            self._ended.set()
