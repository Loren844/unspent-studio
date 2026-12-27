"""Three-way merge of a hand edit with the versions the studio saved in the meantime.

Only what a person writes is merged. The state of files always comes from the studio, and is
checked against its inputs afterwards.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from studio_core.rules import next_scene_id
from studio_core.schema import Project, Scene

_PROJECT_FIELDS = (
    "title",
    "topic",
    "language",
    "preset",
    "image_model",
    "voice",
    "music",
    "captions",
)
_SCENE_FIELDS = (
    "narration",
    "image_prompt",
    "motion_prompt",
    "duration_seconds",
    "video_model",
    "seed",
)


@dataclass(frozen=True, slots=True)
class Merged:
    project: Project
    conflicts: list[str]
    """Fields both sides changed. The hand edit won."""


def merge_hand_edit(base: Project, edited: Project, latest: Project) -> Merged:
    """Apply what changed between `base` and `edited` on top of `latest`."""
    merged = latest.model_copy(deep=True)
    conflicts = _merge_fields(base, edited, merged, _PROJECT_FIELDS, "")
    scenes: dict[str, Scene] = {scene.id: scene for scene in merged.scenes}
    renamed = _separate_new_scenes(base, edited, latest)

    for scene in edited.scenes:
        previous, current = base.scene(scene.id), scenes.get(renamed.get(scene.id, scene.id))
        if current is not None and previous is not None:
            conflicts += _merge_fields(
                previous, scene, current, _SCENE_FIELDS, f"scene {scene.id} "
            )
        elif current is None and (previous is None or _differs(previous, scene)):
            # Added by hand, or removed in the app while it was being rewritten by hand.
            new_id = renamed.get(scene.id, scene.id)
            scenes[new_id] = scene.model_copy(update={"id": new_id})

    kept_by_hand = {scene.id for scene in edited.scenes}
    for scene in base.scenes:
        current = scenes.get(scene.id)
        if scene.id not in kept_by_hand and current is not None and not _differs(scene, current):
            del scenes[scene.id]

    by_hand = [renamed.get(scene.id, scene.id) for scene in edited.scenes]
    in_app = [scene.id for scene in latest.scenes]
    shared = [scene.id for scene in base.scenes if scene.id in kept_by_hand]
    moved_by_hand = [scene_id for scene_id in by_hand if scene_id in shared] != shared
    first, second = (by_hand, in_app) if moved_by_hand else (in_app, by_hand)
    order = [scene_id for scene_id in _interleave(first, second) if scene_id in scenes]
    merged.scenes = [
        scenes[scene_id].model_copy(update={"order": number})
        for number, scene_id in enumerate(order, start=1)
    ]
    return Merged(merged, conflicts)


def _merge_fields[T: (Project, Scene)](
    base: T, edited: T, target: T, names: Sequence[str], label: str
) -> list[str]:
    conflicts = []
    for name in names:
        before, by_hand, in_app = (getattr(item, name) for item in (base, edited, target))
        if by_hand == before:
            continue
        if in_app not in (before, by_hand):
            conflicts.append(f"{label}{name}")
        setattr(target, name, by_hand)
    return conflicts


def _differs(first: Scene, second: Scene) -> bool:
    return any(getattr(first, name) != getattr(second, name) for name in _SCENE_FIELDS)


def _separate_new_scenes(base: Project, edited: Project, latest: Project) -> dict[str, str]:
    """New ids for scenes added by hand under an id the app gave to another new scene."""
    taken = {scene.id for project in (base, edited, latest) for scene in project.scenes}
    renamed = {}
    for scene in edited.scenes:
        if base.scene(scene.id) is None and latest.scene(scene.id) is not None:
            renamed[scene.id] = next_scene_id(taken)
            taken.add(renamed[scene.id])
    return renamed


def _interleave(first: Sequence[str], second: Sequence[str]) -> list[str]:
    """`first`, with the items only in `second` placed after the neighbour they had there."""
    order = list(first)
    for index, item in enumerate(second):
        if item not in order:
            position = order.index(second[index - 1]) + 1 if index else 0
            order.insert(position, item)
    return order
