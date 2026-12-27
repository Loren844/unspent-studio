"""Fills the ComfyUI workflows of the `worker` folder with the values of a task."""

import json
from pathlib import Path
from typing import Any

from studio_core.compute.base import Gpu, ImageTask, Task
from studio_core.models import ImageModel, VideoModel

WORKER = Path(__file__).resolve().parents[3] / "worker"

type Workflow = dict[str, Any]

VIDEO_SIZES: dict[VideoModel, dict[Gpu, tuple[int, int]]] = {
    VideoModel.WAN22: {Gpu.A100: (720, 1280), Gpu.L4: (480, 832)},
    VideoModel.LTX25: {Gpu.A100: (704, 1280), Gpu.L4: (704, 1280)},
}
"""Render sizes each GPU handles in reasonable time. Assembly scales everything to 1080x1920."""


def build_workflow(task: Task, gpu: Gpu, keyframe: str | None) -> Workflow:
    """`keyframe` is the name the image was given when it was uploaded to ComfyUI."""
    path = WORKER / "workflows" / f"{task.model.value}.json"
    workflow: Workflow = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(task, ImageTask):
        _set(workflow, "Prompt", text=task.prompt)
        _set(workflow, "Canvas", width=task.width, height=task.height)
        if task.model is ImageModel.FLUX2_KLEIN:
            _set(workflow, "Noise", noise_seed=task.seed)
            _set(workflow, "Schedule", width=task.width, height=task.height)
        else:
            _set(workflow, "Noise", seed=task.seed)
        return workflow

    width, height = VIDEO_SIZES[task.model][gpu]
    _set(workflow, "Prompt", text=task.prompt)
    _set(workflow, "Noise", noise_seed=task.seed)
    _set(workflow, "Keyframe", image=keyframe)
    _set(workflow, "Fit keyframe", width=width, height=height)
    if task.model is VideoModel.LTX25:
        # The first pass runs at half size; the upscaler doubles it.
        _set(workflow, "Canvas", width=width // 2, height=height // 2, length=task.frames)
        _set(workflow, "Audio canvas", frames_number=task.frames)
    else:
        _set(workflow, "Canvas", width=width, height=height, length=task.frames)
    return workflow


def _set(workflow: Workflow, title: str, **inputs: object) -> None:
    [node] = [node for node in workflow.values() if node["_meta"]["title"] == title]
    unknown = set(inputs) - set(node["inputs"])
    if unknown:
        raise ValueError(f"node '{title}' has no input named {', '.join(sorted(unknown))}")
    node["inputs"].update(inputs)
