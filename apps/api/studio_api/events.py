"""Live updates over WebSocket.

Events come from watching the files, not from hooks in the code. A render started from the CLI or
by an assistant through MCP therefore shows up in the browser exactly like one started there.
"""

import logging
from collections.abc import AsyncIterator
from pathlib import Path

from anyio import sleep, to_thread
from studio_core.errors import StudioError
from studio_pipeline.studio import Studio

from studio_api.views import Event, JobEvent, ProjectEvent, VideoEvent

_POLL_SECONDS = 0.3

type _Stamp = tuple[int, int]

logger = logging.getLogger(__name__)


def _stamps(root: Path) -> dict[Path, _Stamp]:
    stamps: dict[Path, _Stamp] = {}
    for pattern in ("*/project.json", "*/jobs/*.json", "*/production/latest.json"):
        for path in root.glob(pattern):
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            stamps[path] = (stat.st_mtime_ns, stat.st_ino)
    return stamps


async def watch(studio: Studio) -> AsyncIterator[Event]:
    """Yield an event for every project, job or production file that changes from now on."""
    root = studio.settings.projects
    seen = await to_thread.run_sync(_stamps, root)
    while True:
        await sleep(_POLL_SECONDS)
        current = await to_thread.run_sync(_stamps, root)
        changed = [path for path, stamp in current.items() if seen.get(path) != stamp]
        seen = current
        for path in changed:
            try:
                event = await to_thread.run_sync(_describe, studio, path)
                if event is not None:
                    yield event
            except StudioError as error:
                # For instance a hand edit in progress. The next save triggers a new event.
                logger.warning("Skipped a change: %s", error)


def _describe(studio: Studio, path: Path) -> Event | None:
    if path.parent.name == "production":
        project_id = path.parent.parent.name
        video = studio.production(project_id)
        return VideoEvent(project_id=project_id, video=video) if video else None
    if path.parent.name == "jobs":
        return JobEvent(job=studio.job(path.parent.parent.name, path.stem))
    loaded = studio.store.load(path.parent.name)
    return ProjectEvent(project_id=loaded.project.id, etag=loaded.etag)
