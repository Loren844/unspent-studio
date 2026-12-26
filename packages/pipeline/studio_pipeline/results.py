"""Attaches finished files to their scene.

A file's name contains the fingerprint of the inputs that made it. A result that was downloaded
but never recorded, because the disk filled up or `project.json` was unreadable at that moment, is
therefore still recognized later and is not paid for twice.
"""

from dataclasses import dataclass, replace
from pathlib import Path

from studio_core.errors import StudioError
from studio_core.fingerprints import image_fingerprint, video_fingerprint
from studio_core.media import probe
from studio_core.rules import scenes_needing_keyframe, scenes_needing_video
from studio_core.schema import AssetState, Project, Review, Scene
from studio_core.store import ProjectStore


@dataclass(frozen=True, slots=True)
class Result:
    scene_id: str
    is_image: bool
    fingerprint: str
    media_seconds: float
    compute_seconds: float = 0.0
    units: float = 0.0
    simulated: bool = False

    @property
    def path(self) -> str:
        """Placeholders have their own names, so that one is never recovered as a real render."""
        name = f"image-{self.fingerprint}.png" if self.is_image else f"video-{self.fingerprint}.mp4"
        prefix = "simulated-" if self.simulated else ""
        return f"assets/{self.scene_id}/{prefix}{name}"


def expected_fingerprint(project: Project, scene_id: str, *, is_image: bool) -> str | None:
    """What a finished file must be made of to be valid for this scene right now."""
    scene = project.scene(scene_id)
    if scene is None:
        return None
    return image_fingerprint(project, scene) if is_image else video_fingerprint(project, scene)


def attach(project: Project, folder: Path, result: Result) -> None:
    """Record a file that is already in place, unless the scene changed since it was made."""
    scene = project.scene(result.scene_id)
    expected = expected_fingerprint(project, result.scene_id, is_image=result.is_image)
    if scene is None or expected != result.fingerprint:
        return
    asset = scene.image if result.is_image else scene.video
    if result.simulated and asset.state is AssetState.DONE and not asset.simulated:
        # Another process recorded a real file meanwhile. It cost units: keep it.
        return
    if asset.path is not None and asset.path != result.path:
        (folder / asset.path).unlink(missing_ok=True)
    asset.path = result.path
    asset.fingerprint = result.fingerprint
    asset.state = AssetState.DONE
    asset.error = None
    asset.compute_seconds = round(result.compute_seconds, 1)
    asset.units = result.units
    asset.simulated = result.simulated
    if result.is_image:
        scene.image.review = Review.PENDING
    else:
        scene.video.media_seconds = round(result.media_seconds, 3)


def recover_unrecorded(store: ProjectStore, project_id: str, *, simulated: bool) -> None:
    """Attach finished files that no scene refers to yet."""
    loaded = store.load(project_id)
    project, folder = loaded.project, loaded.root
    found: list[Result] = []
    for scenes, is_image in (
        (scenes_needing_keyframe(project), True),
        (scenes_needing_video(project), False),
    ):
        found += [
            result
            for scene in scenes
            if (
                result := _finished_file(
                    project, folder, scene, is_image=is_image, simulated=simulated
                )
            )
            is not None
        ]
    if found:

        def change(current: Project) -> None:
            for result in found:
                attach(current, folder, result)

        store.update(project_id, change)


def _finished_file(
    project: Project, folder: Path, scene: Scene, *, is_image: bool, simulated: bool
) -> Result | None:
    fingerprint = expected_fingerprint(project, scene.id, is_image=is_image)
    if fingerprint is None:
        return None
    result = Result(scene.id, is_image, fingerprint, media_seconds=0, simulated=simulated)
    path = folder / result.path
    if not path.is_file():
        return None
    try:
        return replace(result, media_seconds=probe(path).seconds)
    except StudioError:
        return None
