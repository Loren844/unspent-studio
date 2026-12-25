"""How long each scene lasts, and how that maps to what a video model can render.

A scene lasts as long as its narration plus a short breath, or its requested duration if that is
longer. When a model cannot render that long, the clip is slowed down slightly. Past
`MAX_STRETCH` the slowdown becomes visible, so the scene has to be split instead.
"""

import math
from dataclasses import dataclass

from studio_core.errors import NotReadyError
from studio_core.models import VIDEO_MODELS
from studio_core.schema import AssetState, Scene

SCENE_TAIL_SECONDS = 0.35
MAX_STRETCH = 1.25


@dataclass(frozen=True, slots=True)
class ClipPlan:
    scene_seconds: float
    frames: int
    fps: int

    @property
    def clip_seconds(self) -> float:
        return self.frames / self.fps

    @property
    def stretch(self) -> float:
        """Playback slowdown needed for the clip to cover the scene."""
        return max(1.0, self.scene_seconds / self.clip_seconds)


def scene_seconds(scene: Scene) -> float | None:
    """Final length of the scene, or None until its narration has been recorded."""
    if scene.voice.state is not AssetState.DONE or scene.voice.media_seconds is None:
        return None
    narrated = scene.voice.media_seconds + SCENE_TAIL_SECONDS
    return round(max(narrated, scene.duration_seconds or 0.0), 3)


def longest_scene_seconds(scene: Scene) -> float:
    return VIDEO_MODELS[scene.video_model].max_seconds * MAX_STRETCH


def is_too_long(scene: Scene) -> bool:
    seconds = scene_seconds(scene)
    return seconds is not None and seconds > longest_scene_seconds(scene)


def plan_clip(scene: Scene) -> ClipPlan:
    seconds = scene_seconds(scene)
    if seconds is None:
        raise NotReadyError(
            f"Scene {scene.order} has no narration yet.",
            hint="Generate the voice first: clip length follows the narration.",
        )
    spec = VIDEO_MODELS[scene.video_model]
    if is_too_long(scene):
        excess = math.ceil((seconds - longest_scene_seconds(scene)) * 10) / 10
        raise NotReadyError(
            f"Scene {scene.order} is {excess:.1f} s too long: {spec.label} covers "
            f"{longest_scene_seconds(scene):.1f} s at most.",
            hint="Split the scene in two or shorten it.",
        )
    return ClipPlan(scene_seconds=seconds, frames=spec.frames_for(seconds), fps=spec.fps)
