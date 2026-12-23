import json
import threading
from pathlib import Path

import pytest
from studio_core.errors import ConflictError, InvalidProjectError, NotFoundError
from studio_core.schema import AssetState, Project
from studio_core.store import LoadedProject, ProjectStore, slugify, write_atomic


def edit_file(loaded: LoadedProject, **changes: object) -> None:
    path = loaded.root / "project.json"
    data = json.loads(path.read_text())
    data.update(changes)
    path.write_text(json.dumps(data))


def test_ids_are_readable_and_unique(store: ProjectStore) -> None:
    for expected in ("cafe-at-night", "cafe-at-night-2"):
        created = store.create(
            lambda id_: Project(id=id_, title="Caf\u00e9 at night!"), title="Caf\u00e9 at night!"
        )
        assert created.project.id == expected
    assert slugify("\u65e5\u672c") == "project"


def test_an_edit_based_on_an_old_version_is_refused(
    store: ProjectStore, finished: LoadedProject
) -> None:
    store.edit("tide-pools", finished.etag, lambda p: setattr(p, "topic", "first"))
    with pytest.raises(ConflictError, match="Nothing was saved"):
        store.edit("tide-pools", finished.etag, lambda p: setattr(p, "topic", "second"))
    assert store.load("tide-pools").project.topic == "first"


def test_a_hand_edit_makes_open_forms_conflict(
    store: ProjectStore, finished: LoadedProject
) -> None:
    edit_file(finished, topic="typed in an editor")
    with pytest.raises(ConflictError):
        store.edit("tide-pools", finished.etag, lambda p: setattr(p, "topic", "from the UI"))
    loaded = store.load("tide-pools")
    assert loaded.project.topic == "typed in an editor"
    assert loaded.warnings == []


def test_a_hand_edit_invalidates_like_any_other_edit(
    store: ProjectStore, finished: LoadedProject
) -> None:
    data = json.loads((finished.root / "project.json").read_text())
    data["scenes"][0]["image_prompt"] = "Edited by hand"
    (finished.root / "project.json").write_text(json.dumps(data))
    scenes = store.load("tide-pools").project.scenes
    assert [s.image.state for s in scenes] == [AssetState.PENDING, AssetState.DONE, AssetState.DONE]


def test_an_outdated_hand_edit_keeps_newer_renders_and_a_backup(
    store: ProjectStore, finished: LoadedProject
) -> None:
    opened_in_editor = json.loads((finished.root / "project.json").read_text())
    opened_in_editor["scenes"][0]["video"] = {"state": "running"}
    opened_in_editor["title"] = "Edited title"
    newer = store.update("tide-pools", lambda p: setattr(p, "topic", "saved by the app"))
    (finished.root / "project.json").write_text(json.dumps(opened_in_editor))

    loaded = store.load("tide-pools")

    assert loaded.project.title == "Edited title"
    assert loaded.project.scenes[0].video.state is AssetState.DONE
    assert loaded.project.revision > newer.project.revision
    assert "older copy" in loaded.warnings[0]
    [backup] = (finished.root / "conflicts").iterdir()
    assert json.loads(backup.read_text())["topic"] == "saved by the app"
    assert store.load("tide-pools").warnings == []


def test_concurrent_updates_are_all_kept(store: ProjectStore, finished: LoadedProject) -> None:
    def bump() -> None:
        for _ in range(10):
            store.update(
                "tide-pools", lambda p: setattr(p.export, "attempts", p.export.attempts + 1)
            )

    threads = [threading.Thread(target=bump) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert store.load("tide-pools").project.export.attempts == 40


def test_a_failed_write_leaves_the_previous_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "project.json"
    write_atomic(path, b"old")

    def fail(_: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("studio_core.store.os.fsync", fail)
    with pytest.raises(OSError, match="disk full"):
        write_atomic(path, b"new")
    assert path.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [path]


def test_an_invalid_file_names_the_field(store: ProjectStore, finished: LoadedProject) -> None:
    edit_file(finished, language="klingon")
    with pytest.raises(InvalidProjectError, match="language"):
        store.load("tide-pools")


@pytest.mark.parametrize("path", ["/etc/passwd", "../secret", "assets/../../x"])
def test_asset_paths_cannot_leave_the_project(
    store: ProjectStore, finished: LoadedProject, path: str
) -> None:
    edit_file(finished, music={"path": path})
    with pytest.raises(InvalidProjectError, match="path"):
        store.load("tide-pools")


@pytest.mark.parametrize("project_id", ["missing", "..", "a/b", ""])
def test_unknown_projects_are_reported(store: ProjectStore, project_id: str) -> None:
    with pytest.raises(NotFoundError):
        store.load(project_id)
