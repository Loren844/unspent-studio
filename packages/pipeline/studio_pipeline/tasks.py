"""Translates scenes into the tasks a compute provider understands."""

from pathlib import Path

from studio_core.compute.base import ImageTask, Task, VideoTask
from studio_core.errors import NotReadyError
from studio_core.fingerprints import image_prompt, motion_prompt
from studio_core.models import IMAGE_MODELS
from studio_core.presets import image_model
from studio_core.schema import Project, Scene
from studio_core.timing import plan_clip


def image_task(project: Project, scene: Scene) -> ImageTask:
    model = image_model(project)
    spec = IMAGE_MODELS[model]
    return ImageTask(
        scene_id=scene.id,
        model=model,
        prompt=image_prompt(project, scene),
        width=spec.width,
        height=spec.height,
        seed=scene.seed,
    )


def video_task(project: Project, root: Path, scene: Scene) -> VideoTask:
    if scene.image.path is None:
        raise NotReadyError(f"Scene {scene.order} has no keyframe.")
    plan = plan_clip(scene)
    return VideoTask(
        scene_id=scene.id,
        model=scene.video_model,
        prompt=motion_prompt(project, scene),
        keyframe=root / scene.image.path,
        frames=plan.frames,
        fps=plan.fps,
        seed=scene.seed,
    )


def is_current(project: Project, root: Path, task: Task) -> bool:
    """False when the scene was edited or removed after the task was created."""
    scene = project.scene(task.scene_id)
    if scene is None:
        return False
    if isinstance(task, ImageTask):
        return image_task(project, scene) == task
    try:
        return video_task(project, root, scene) == task
    except NotReadyError:
        return False
