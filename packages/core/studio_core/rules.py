"""State rules: what an edit invalidates, and what may start next."""

import secrets
from collections.abc import Sequence
from pathlib import Path

from studio_core.errors import ConflictError, NotFoundError, NotReadyError
from studio_core.fingerprints import (
    export_fingerprint,
    image_fingerprint,
    video_fingerprint,
    voice_fingerprint,
)
from studio_core.schema import (
    Asset,
    AssetState,
    ImageAsset,
    Project,
    ProjectSettings,
    Review,
    Scene,
    SceneDraft,
    TimedAsset,
)

IN_PROGRESS = frozenset({AssetState.QUEUED, AssetState.RUNNING})


def new_seed() -> int:
    return secrets.randbelow(2**32)


def reconcile(project: Project, root: Path, *, keep_simulated: bool = True) -> None:
    """Reset every finished asset whose inputs changed or whose file is gone.

    Without `keep_simulated`, placeholders are reset too: a real clip must not start from one.

    Order matters: a clip depends on its keyframe and narration, the export on every clip.
    """
    for scene in project.scenes:
        if _outdated(scene.voice, voice_fingerprint(project, scene), root):
            scene.voice = TimedAsset()
        if scene.image.simulated and not keep_simulated:
            scene.image = ImageAsset()
        if scene.video.simulated and not keep_simulated:
            scene.video = TimedAsset()
        if _outdated(scene.image, image_fingerprint(project, scene), root):
            scene.image = ImageAsset()
        if _clip_is_outdated(project, scene, root):
            scene.video = TimedAsset()
    if _outdated(project.export, export_fingerprint(project), root):
        project.export = TimedAsset()


def _outdated(asset: Asset, expected: str | None, root: Path) -> bool:
    if asset.state is not AssetState.DONE:
        return False
    if asset.fingerprint is None or asset.fingerprint != expected:
        return True
    return asset.path is None or not (root / asset.path).is_file()


def _clip_is_outdated(project: Project, scene: Scene, root: Path) -> bool:
    """A clip outlives a narration edit until the new recording shows whether its length changed.

    Fixing a typo rarely changes the frame count, and re-rendering the clip would cost units.
    """
    awaiting_narration = scene.voice.state is not AssetState.DONE
    if awaiting_narration and scene.image.state is AssetState.DONE:
        return _outdated(scene.video, scene.video.fingerprint, root)
    return _outdated(scene.video, video_fingerprint(project, scene), root)


def release_interrupted(project: Project) -> None:
    """Put assets a dead job left queued or running back to pending."""
    assets: list[Asset] = [project.export]
    for scene in project.scenes:
        assets += [scene.voice, scene.image, scene.video]
    for asset in assets:
        if asset.state in IN_PROGRESS:
            asset.state = AssetState.PENDING


def apply_settings(project: Project, settings: ProjectSettings) -> None:
    for name in settings.model_fields_set:
        value = getattr(settings, name)
        if value is not None:
            setattr(project, name, value)


def apply_storyboard(project: Project, drafts: Sequence[SceneDraft]) -> None:
    """Replace the scene list. A draft carrying a known id keeps that scene's files."""
    known = {scene.id: scene for scene in project.scenes}
    taken = set(known)
    scenes: list[Scene] = []
    for order, draft in enumerate(drafts, start=1):
        previous = known.get(draft.id) if draft.id else None
        scene_id = draft.id or next_scene_id(taken)
        taken.add(scene_id)
        fields = draft.model_dump(exclude={"id", "seed"})
        if previous is None:
            seed = new_seed() if draft.seed is None else draft.seed
            scenes.append(Scene(id=scene_id, order=order, seed=seed, **fields))
            continue
        seed = previous.seed if draft.seed is None else draft.seed
        scenes.append(previous.model_copy(update={**fields, "order": order, "seed": seed}))
    project.scenes = scenes


def next_scene_id(taken: set[str]) -> str:
    number = 1
    while f"s{number}" in taken:
        number += 1
    return f"s{number}"


def require_scene(project: Project, scene_id: str) -> Scene:
    scene = project.scene(scene_id)
    if scene is None:
        raise NotFoundError(f"Project '{project.id}' has no scene '{scene_id}'.")
    return scene


def review_keyframe(
    project: Project, scene_id: str, seen_fingerprint: str, decision: Review
) -> None:
    """Record a human decision about the keyframe they saw, identified by its fingerprint.

    Rejecting picks a new seed so the next render differs.
    """
    scene = require_scene(project, scene_id)
    if scene.image.state is not AssetState.DONE:
        raise NotReadyError(
            f"Scene {scene.order} has no finished keyframe to review.",
            hint="Render the keyframes first.",
        )
    if scene.image.fingerprint != seen_fingerprint:
        raise ConflictError(
            f"The keyframe of scene {scene.order} changed since it was shown. "
            "No decision was recorded.",
            hint="Look at the new one first.",
        )
    if decision is Review.REJECTED:
        scene.seed = new_seed()
        scene.image = ImageAsset(review=Review.REJECTED)
        scene.video = TimedAsset()
        return
    scene.image.review = decision


def scenes_needing_voice(project: Project) -> list[Scene]:
    return [
        scene
        for scene in project.scenes
        if scene.narration and scene.voice.state is not AssetState.DONE
    ]


def scenes_needing_keyframe(project: Project) -> list[Scene]:
    return [
        scene
        for scene in project.scenes
        if scene.image_prompt and scene.image.state is not AssetState.DONE
    ]


def scenes_needing_video(project: Project) -> list[Scene]:
    """Only scenes with an approved keyframe: an unreviewed image never reaches a paid render."""
    return [
        scene
        for scene in project.scenes
        if scene.image.state is AssetState.DONE
        and scene.image.review is Review.APPROVED
        and scene.video.state is not AssetState.DONE
    ]
