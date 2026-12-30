"""Runs work in a process of its own, which outlives the assistant that asked for it."""

import subprocess
import sys
from collections.abc import Callable, Sequence
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel
from studio_core.errors import NotReadyError, StudioError

from studio_pipeline.jobs import Job
from studio_pipeline.quotes import Approval, RenderKind
from studio_pipeline.studio import Studio


class Work(StrEnum):
    VOICE = "voice"
    RENDER = "render"
    ASSEMBLE = "assemble"
    VIDEO = "video"
    MESH3D = "mesh3d"


class Request(BaseModel):
    project_id: str
    work: Work
    kind: RenderKind | None = None
    approval: Approval | None = None


class Reply(BaseModel):
    """The first and only line a worker prints, once the work has started or was refused."""

    job: Job | None = None
    error: str | None = None
    hint: str = ""


type Launcher = Callable[[Request], Job | None]
"""Starts the work and returns its job. A whole video has several, so it returns None."""


def begin(studio: Studio, request: Request) -> Job | None:
    """Start the work in this process."""
    if request.work is Work.VOICE:
        return studio.start_voice(request.project_id)
    if request.work is Work.ASSEMBLE:
        return studio.start_assembly(request.project_id)
    if request.approval is None:
        raise NotReadyError("This work needs an approved estimate.")
    if request.work is Work.VIDEO:
        studio.start_video(request.project_id, request.approval)
        return None
    if request.work is Work.MESH3D:
        return studio.start_mesh_render(request.project_id, request.approval)
    if request.kind is None:
        raise NotReadyError("Choose between keyframes and videos.")
    return studio.start_render(request.project_id, request.kind, request.approval)


class DetachedLauncher:
    """Hands the work to `command`, in its own session: closing the client does not reach it."""

    def __init__(self, command: Sequence[str], log: Path) -> None:
        self._command = command
        self._log = log
        self._processes: list[subprocess.Popen[str]] = []

    def __call__(self, request: Request) -> Job | None:
        self._processes = [item for item in self._processes if item.poll() is None]
        self._log.parent.mkdir(parents=True, exist_ok=True)
        self._log.touch(mode=0o600)
        with self._log.open("a") as log:
            process = subprocess.Popen(
                [sys.executable, *self._command],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
                start_new_session=True,
            )
        self._processes.append(process)
        if process.stdin is None or process.stdout is None:
            raise StudioError("The background process has no input or output.")
        with process.stdin, process.stdout:
            process.stdin.write(request.model_dump_json())
            process.stdin.close()
            line = process.stdout.readline()
        if not line:
            raise StudioError("The background process did not start.", hint=f"See {self._log}.")
        reply = Reply.model_validate_json(line)
        if reply.error is not None:
            raise StudioError(reply.error, hint=reply.hint)
        return reply.job
