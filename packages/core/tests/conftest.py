from pathlib import Path

import pytest
from studio_core.fingerprints import (
    export_fingerprint,
    image_fingerprint,
    video_fingerprint,
    voice_fingerprint,
)
from studio_core.rules import apply_storyboard
from studio_core.schema import AssetState, Project, Review, SceneDraft
from studio_core.store import LoadedProject, ProjectStore


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    return ProjectStore(tmp_path / "projects")


def finish_everything(project: Project, root: Path) -> None:
    """Mark every asset as rendered, with files on disk and matching fingerprints."""

    def touch(name: str) -> str:
        (root / "assets").mkdir(exist_ok=True)
        (root / "assets" / name).write_bytes(b"media")
        return f"assets/{name}"

    for scene in project.scenes:
        scene.voice.path = touch(f"{scene.id}.wav")
        scene.voice.media_seconds = 3.0
        scene.voice.fingerprint = voice_fingerprint(project, scene)
        scene.voice.state = AssetState.DONE
        scene.image.path = touch(f"{scene.id}.png")
        scene.image.fingerprint = image_fingerprint(project, scene)
        scene.image.state = AssetState.DONE
        scene.image.review = Review.APPROVED
        scene.video.path = touch(f"{scene.id}.mp4")
        scene.video.fingerprint = video_fingerprint(project, scene)
        scene.video.state = AssetState.DONE
    project.export.path = touch("short.mp4")
    project.export.fingerprint = export_fingerprint(project)
    project.export.state = AssetState.DONE


@pytest.fixture
def finished(store: ProjectStore) -> LoadedProject:
    """A three-scene project where everything is rendered."""
    created = store.create(lambda id_: Project(id=id_, title="Tide pools"), title="Tide pools")
    drafts = [
        SceneDraft(narration=f"Line {n}.", image_prompt=f"Pool {n}", motion_prompt="Drift")
        for n in range(1, 4)
    ]

    def change(project: Project) -> None:
        apply_storyboard(project, drafts)
        finish_everything(project, created.root)

    return store.update(created.project.id, change)
