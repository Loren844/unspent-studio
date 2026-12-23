"""Reads and writes projects on disk without ever losing an edit.

Three writers can touch the same `project.json`: a person in the UI or the CLI, an assistant
through MCP, and someone with a text editor. The rules:

* writes are atomic and serialized by a file lock;
* a user edit presents the etag it was based on, and is refused when the file moved on;
* a render only updates its own asset, on a fresh copy read under the lock;
* a hand edit saved from an outdated copy is merged, and the version it replaced is kept.
"""

import hashlib
import os
import re
import shutil
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from filelock import FileLock
from pydantic import ValidationError

from studio_core.errors import ConflictError, InvalidProjectError, NotFoundError, StudioError
from studio_core.rules import reconcile
from studio_core.schema import Project, Scene, utc_now

PROJECT_FILE = "project.json"
_PRIVATE_DIR = ".studio"
_LAST_SAVED = "last-saved.json"
_CONFLICTS_DIR = "conflicts"
_LOCK_TIMEOUT_SECONDS = 15


@dataclass(frozen=True, slots=True)
class LoadedProject:
    project: Project
    etag: str
    root: Path
    warnings: list[str] = field(default_factory=list)


def write_atomic(path: Path, data: bytes) -> None:
    """Replace `path` in one step, so a crash leaves either the old or the new content."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _etag(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:20]


def _parse(data: bytes, path: Path) -> Project:
    try:
        return Project.model_validate_json(data)
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"]) or "file"
        raise InvalidProjectError(
            f"{path.parent.name}/{path.name} is not valid: {location}: {first['msg']}.",
            hint="Fix that field, or restore the copy in the project's .studio folder.",
        ) from error


def slugify(title: str) -> str:
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_title.lower()).strip("-")
    return slug[:48].rstrip("-") or "project"


class ProjectStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def folder(self, project_id: str) -> Path:
        folder = self.root / project_id
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", project_id) or not folder.is_dir():
            raise NotFoundError(
                f"There is no project named '{project_id}'.", hint="List projects to see their ids."
            )
        return folder

    def ids(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(path.parent.name for path in self.root.glob(f"*/{PROJECT_FILE}"))

    def create(self, build: Callable[[str], Project], *, title: str) -> LoadedProject:
        """Create a project under a free id derived from its title."""
        self.root.mkdir(parents=True, exist_ok=True)
        base = slugify(title)
        number = 1
        while True:
            project_id = base if number == 1 else f"{base}-{number}"
            try:
                (self.root / project_id).mkdir()
                break
            except FileExistsError:
                number += 1
        project = build(project_id)
        with self._locked(project_id) as folder:
            self._write(folder, project)
        return self.load(project_id)

    def load(self, project_id: str) -> LoadedProject:
        with self._locked(project_id) as folder:
            return self._read(folder)

    def edit(self, project_id: str, etag: str, change: Callable[[Project], None]) -> LoadedProject:
        """Apply a user edit based on the version identified by `etag`."""
        with self._locked(project_id) as folder:
            current = self._read(folder)
            if current.etag != etag:
                raise ConflictError(
                    f"Project '{project_id}' changed since you opened it. Nothing was saved.",
                    hint="Reload it, then apply your change again.",
                )
            return self._change(current, change)

    def update(self, project_id: str, change: Callable[[Project], None]) -> LoadedProject:
        """Apply a narrow change to whatever the current version is.

        Meant for render state and single-field actions, never for a form or a whole storyboard.
        """
        with self._locked(project_id) as folder:
            return self._change(self._read(folder), change)

    def delete(self, project_id: str) -> None:
        shutil.rmtree(self.folder(project_id))

    @contextmanager
    def _locked(self, project_id: str) -> Iterator[Path]:
        folder = self.folder(project_id)
        private = folder / _PRIVATE_DIR
        private.mkdir(exist_ok=True)
        lock = FileLock(private / "project.lock", timeout=_LOCK_TIMEOUT_SECONDS)
        try:
            lock.acquire()
        except TimeoutError as error:
            raise StudioError(
                f"Project '{project_id}' is locked by another process.", hint="Try again shortly."
            ) from error
        try:
            yield folder
        finally:
            lock.release()

    def _change(self, current: LoadedProject, change: Callable[[Project], None]) -> LoadedProject:
        before = current.project.model_dump()
        change(current.project)
        reconcile(current.project, current.root)
        if current.project.model_dump() == before:
            return current
        etag = self._write(current.root, current.project)
        return LoadedProject(current.project, etag, current.root, current.warnings)

    def _read(self, folder: Path) -> LoadedProject:
        path = folder / PROJECT_FILE
        try:
            data = path.read_bytes()
        except FileNotFoundError as error:
            raise NotFoundError(f"Project '{folder.name}' has no {PROJECT_FILE}.") from error
        project = _parse(data, path)
        if project.id != folder.name:
            raise InvalidProjectError(
                f"{folder.name}/{PROJECT_FILE} declares the id '{project.id}'.",
                hint="The id must match the folder name.",
            )
        warnings = self._absorb_hand_edit(folder, data, project)
        before = project.model_dump()
        reconcile(project, folder)
        etag = _etag(data)
        if warnings or project.model_dump() != before:
            etag = self._write(folder, project)
        return LoadedProject(project, etag, folder, warnings)

    def _absorb_hand_edit(self, folder: Path, data: bytes, project: Project) -> list[str]:
        """Merge a file that was edited outside the app from an outdated copy."""
        snapshot = folder / _PRIVATE_DIR / _LAST_SAVED
        if not snapshot.is_file():
            return []
        saved = snapshot.read_bytes()
        if saved == data:
            return []
        last = _parse(saved, snapshot)
        if project.revision == last.revision:
            return []
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        backup = Path(_CONFLICTS_DIR) / f"project-r{last.revision}-{stamp}.json"
        write_atomic(folder / backup, saved)
        project.revision = last.revision
        project.export = last.export
        for scene in project.scenes:
            previous = last.scene(scene.id)
            if previous is not None:
                _keep_assets(scene, previous)
        return [
            f"{PROJECT_FILE} was edited by hand from an older copy. Your text was kept, finished "
            f"files were carried over, and the version it replaced is in {backup.as_posix()}."
        ]

    def _write(self, folder: Path, project: Project) -> str:
        project.revision += 1
        project.updated_at = utc_now()
        data = (project.model_dump_json(indent=2) + "\n").encode()
        write_atomic(folder / PROJECT_FILE, data)
        write_atomic(folder / _PRIVATE_DIR / _LAST_SAVED, data)
        return _etag(data)


def _keep_assets(scene: Scene, previous: Scene) -> None:
    scene.voice = previous.voice
    scene.image = previous.image
    scene.video = previous.video
