"""Hashes of the inputs behind each asset.

An asset is up to date when its stored fingerprint equals the one computed here. Nothing has to
remember to invalidate anything, so an edit made by hand behaves like one made in the app.
"""

import hashlib
import json

from studio_core.models import VIDEO_MODELS
from studio_core.presets import PRESETS, image_model
from studio_core.schema import Asset, AssetState, CaptionStyle, Project, Scene
from studio_core.timing import is_too_long, plan_clip, scene_seconds


def _digest(*parts: object) -> str:
    canonical = json.dumps(parts, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def _sentences(*parts: str) -> str:
    return " ".join(
        part if part.endswith((".", "!", "?")) else f"{part}." for part in parts if part
    )


def image_prompt(project: Project, scene: Scene) -> str:
    return _sentences(scene.image_prompt, PRESETS[project.preset].image_style)


def motion_prompt(project: Project, scene: Scene) -> str:
    return _sentences(scene.motion_prompt, PRESETS[project.preset].motion_style)


def voice_fingerprint(project: Project, scene: Scene) -> str:
    return _digest("voice", scene.narration, project.language, project.voice.model_dump())


def image_fingerprint(project: Project, scene: Scene) -> str:
    return _digest("image", image_prompt(project, scene), image_model(project), scene.seed)


def video_fingerprint(project: Project, scene: Scene) -> str | None:
    """None while the clip cannot be planned: it needs a keyframe and a narration that fits."""
    if scene.image.state is not AssetState.DONE or scene_seconds(scene) is None:
        return None
    if is_too_long(scene):
        return None
    return _digest(
        "video",
        scene.image.fingerprint,
        motion_prompt(project, scene),
        scene.video_model,
        VIDEO_MODELS[scene.video_model].fps,
        plan_clip(scene).frames,
        scene.seed,
    )


def export_fingerprint(project: Project) -> str | None:
    """None until every scene has a narration and a clip."""
    parts: list[object] = []
    for scene in project.scenes:
        if not (_is_done(scene.voice) and _is_done(scene.video)):
            return None
        parts.append([scene.voice.fingerprint, scene.video.fingerprint, scene_seconds(scene)])
        if project.captions is not CaptionStyle.OFF:
            parts.append(scene.narration)
    if not parts:
        return None
    music = project.music.model_dump() if project.music else None
    return _digest("export", parts, music, project.captions, project.format.model_dump())


def _is_done(asset: Asset) -> bool:
    return asset.state is AssetState.DONE
