"""Atomic, locked on-disk store for 3D model projects (`models3d/<id>/model.json`)."""

import hashlib
import re
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from filelock import FileLock
from pydantic import ValidationError

from studio_core.errors import ConflictError, InvalidProjectError, NotFoundError
from studio_core.mesh_schema import MeshProject, reconcile_mesh
from studio_core.schema import utc_now
from studio_core.store import slugify, write_atomic

MODEL_FILE = "model.json"
_LOCK_TIMEOUT_SECONDS = 15


@dataclass(frozen=True, slots=True)
class LoadedMeshProject:
    project: MeshProject
    etag: str
    root: Path
    warnings: list[str] = field(default_factory=list)


def _etag(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:20]


def _parse(data: bytes, path: Path) -> MeshProject:
    try:
        return MeshProject.model_validate_json(data)
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"]) or "file"
        raise InvalidProjectError(
            f"{path.parent.name}/{path.name} is not valid: {location}: {first['msg']}.",
            hint="Check the JSON file or recreate the 3D model project.",
        ) from error


class MeshStore:
    """Stores 3D model projects as self-contained folders under `<home>/models3d/`."""

    def __init__(self, root: Path, *, keep_simulated: bool = True) -> None:
        self.root = root
        self._keep_simulated = keep_simulated

    def folder(self, model_id: str) -> Path:
        folder = self.root / model_id
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", model_id) or not folder.is_dir():
            raise NotFoundError(
                f"There is no 3D model named '{model_id}'.",
                hint="List 3D models to see their ids.",
            )
        return folder

    def ids(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(path.parent.name for path in self.root.glob(f"*/{MODEL_FILE}"))

    def create(self, build: Callable[[str], MeshProject], *, title: str) -> LoadedMeshProject:
        self.root.mkdir(parents=True, exist_ok=True)
        base = slugify(title)
        number = 1
        while True:
            model_id = base if number == 1 else f"{base}-{number}"
            folder = self.root / model_id
            try:
                folder.mkdir()
                break
            except FileExistsError:
                number += 1
        try:
            project = build(model_id)
            with self._locked(model_id) as locked:
                self._write(locked, project)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return self.load(model_id)

    def load(self, model_id: str) -> LoadedMeshProject:
        with self._locked(model_id) as locked:
            path = locked / MODEL_FILE
            if not path.is_file():
                raise NotFoundError(f"There is no 3D model named '{model_id}'.")
            data = path.read_bytes()
            project = _parse(data, path)
            before = project.model_dump(mode="json")
            reconcile_mesh(project, keep_simulated=self._keep_simulated)
            if project.model_dump(mode="json") != before:
                data = self._write(locked, project)
            return LoadedMeshProject(project=project, etag=_etag(data), root=locked)

    def edit(
        self, model_id: str, etag: str, change: Callable[[MeshProject], None]
    ) -> LoadedMeshProject:
        with self._locked(model_id) as locked:
            path = locked / MODEL_FILE
            data = path.read_bytes()
            if _etag(data) != etag:
                raise ConflictError(
                    f"3D model '{model_id}' changed since you opened it. Nothing was saved.",
                    hint="Reload it, then apply your change again.",
                )
            project = _parse(data, path)
            change(project)
            reconcile_mesh(project, keep_simulated=self._keep_simulated)
            project.revision += 1
            project.updated_at = utc_now()
            saved = self._write(locked, project)
            return LoadedMeshProject(project=project, etag=_etag(saved), root=locked)

    def update(self, model_id: str, change: Callable[[MeshProject], None]) -> LoadedMeshProject:
        with self._locked(model_id) as locked:
            path = locked / MODEL_FILE
            project = _parse(path.read_bytes(), path)
            change(project)
            reconcile_mesh(project, keep_simulated=self._keep_simulated)
            project.revision += 1
            project.updated_at = utc_now()
            saved = self._write(locked, project)
            return LoadedMeshProject(project=project, etag=_etag(saved), root=locked)

    def delete(self, model_id: str) -> None:
        shutil.rmtree(self.folder(model_id))

    @contextmanager
    def _locked(self, model_id: str) -> Iterator[Path]:
        folder = self.folder(model_id)
        lock_file = folder / ".model.lock"
        with FileLock(lock_file, timeout=_LOCK_TIMEOUT_SECONDS):
            yield folder

    def _write(self, folder: Path, project: MeshProject) -> bytes:
        data = (project.model_dump_json(indent=2) + "\n").encode("utf-8")
        write_atomic(folder / MODEL_FILE, data)
        return data
