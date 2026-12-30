"""Fills the ComfyUI workflows of the `worker` folder with the values of a task."""

import json
from pathlib import Path
from typing import Any

from studio_core.compute.base import Gpu, ImageTask, MeshTask, Task
from studio_core.models import ImageModel, MeshOutputMode, VideoModel

WORKER = Path(__file__).resolve().parents[3] / "worker"

type Workflow = dict[str, Any]

VIDEO_SIZES: dict[VideoModel, dict[Gpu, tuple[int, int]]] = {
    VideoModel.WAN22: {Gpu.A100: (720, 1280), Gpu.L4: (480, 832)},
    VideoModel.LTX25: {Gpu.A100: (704, 1280), Gpu.L4: (704, 1280)},
}
"""Render sizes each GPU handles in reasonable time. Assembly scales everything to 1080x1920."""

MESH_UPSAMPLE_RESOLUTION: dict[Gpu, int] = {Gpu.L4: 1024, Gpu.A100: 1536}
"""1536 shape VAE decode OOMs on a 24 GB L4; 1024 stays fast and safe while A100 runs full 1536."""

_VIEW_SLOTS = ("front", "left", "back", "right")
_MAX_NORMAL_BAKE_RES = 2048


def build_workflow(task: Task, gpu: Gpu, keyframe: str | dict[str, str] | None) -> Workflow:
    """`keyframe` is either the uploaded image name or a `{slot: name}` map for 3D views."""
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

    if isinstance(task, MeshTask):
        return _build_mesh_workflow(workflow, task, gpu, keyframe)

    if not isinstance(keyframe, str):
        raise TypeError("Video workflows require a single uploaded keyframe filename.")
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


def _build_mesh_workflow(
    workflow: Workflow,
    task: MeshTask,
    gpu: Gpu,
    uploaded: str | dict[str, str] | None,
) -> Workflow:
    views = {"front": uploaded} if isinstance(uploaded, str) else dict(uploaded or {})
    if "front" not in views:
        raise ValueError("3D workflows require at least a 'front' reference image.")

    _wire_mesh_views(workflow, views, remove_background=task.remove_background)
    _configure_sculpt_stage(workflow, gpu)

    _set(workflow, "Shape upsample", target_resolution=MESH_UPSAMPLE_RESOLUTION[gpu])
    _set_if_present(workflow, "Depth FOV", batch_size=1 if gpu is Gpu.L4 else 4)

    seed_offsets = (
        ("Structure sample", 0),
        ("Shape sample", 1),
        ("Shape upsample sample", 2),
        ("Texture sample", 3),
        ("Sculpt 512 sample", 4),
        ("Sculpt 1024 sample", 5),
        ("Sculpt 1536 sample", 6),
    )
    for title, offset in seed_offsets:
        _set_if_present(workflow, title, seed=task.seed + offset)

    _apply_remesh_preset(workflow, task.mode, gpu)
    _set(workflow, "Decimate", target_face_count=task.target_faces)
    _set_if_present(workflow, "Unwrap UVs", resolution=task.texture_size)
    _set_if_present(workflow, "Bake PBR", texture_size=task.texture_size)
    _set_if_present(
        workflow, "Bake normal", resolution=min(task.texture_size, _MAX_NORMAL_BAKE_RES)
    )
    return workflow


def _configure_sculpt_stage(workflow: Workflow, gpu: Gpu) -> None:
    """Keep Direct3D-V3 1536 on A100, and prune it back to 1024 on 24 GB L4."""
    if gpu is Gpu.A100 or _find_id(workflow, "Sculpt 1536 sample") is None:
        return
    sample_1024_id = _find_id(workflow, "Sculpt 1024 sample")
    decode = _find_node(workflow, "Decode sculpt")
    if sample_1024_id is not None and decode is not None:
        decode["inputs"]["samples"] = [sample_1024_id, 0]
    for title in (
        "Sculpt 1536 model",
        "Sculpt 1536 upsample",
        "Sculpt 1536 CFG",
        "Sculpt 1536 sample",
    ):
        node_id = _find_id(workflow, title)
        if node_id is not None:
            del workflow[node_id]


def _wire_mesh_views(workflow: Workflow, views: dict[str, str], *, remove_background: bool) -> None:
    for slot in _VIEW_SLOTS:
        load_title = f"{slot.capitalize()} view"
        if _find_id(workflow, load_title) is None:
            continue
        if slot in views:
            _set(workflow, load_title, image=views[slot])
            _set(workflow, f"Remove background {slot}", switch=remove_background)
        else:
            _prune_unused_view_slot(workflow, slot)


def _prune_unused_view_slot(workflow: Workflow, slot: str) -> None:
    cond = _find_node(workflow, "Conditioning")
    if cond is not None:
        cond["inputs"].pop(slot, None)
    sculpt_cond = _find_node(workflow, "Sculpt conditioning")
    if sculpt_cond is not None:
        sculpt_cond["inputs"].pop(f"{slot}_image", None)
        sculpt_cond["inputs"].pop(f"{slot}_mask", None)
    for title in (
        f"{slot.capitalize()} view",
        f"Mask {slot}",
        f"Remove background {slot}",
        f"Crop {slot}",
    ):
        node_id = _find_id(workflow, title)
        if node_id is not None:
            del workflow[node_id]


def _apply_remesh_preset(workflow: Workflow, mode: MeshOutputMode, gpu: Gpu) -> None:
    if mode is MeshOutputMode.PRINT_FDM:
        _set(
            workflow,
            "Remesh",
            **{
                "resolution": 512,
                "sign_mode": "solid",
                "sign_mode.fill": 12.0,
                "sign_mode.qef": False,
                "band": 1.5,
                "project_back": 0.0,
                "smooth_iters": 4,
                "drop_small_components": 0.015,
            },
        )
    elif mode is MeshOutputMode.PRINT_RESIN:
        _set(
            workflow,
            "Remesh",
            **{
                "resolution": 1024 if gpu is Gpu.A100 else 768,
                "sign_mode": "solid",
                "sign_mode.fill": 20.0,
                "sign_mode.qef": False,
                "band": 0.75,
                "project_back": 0.5,
                "smooth_iters": 0,
                "drop_small_components": 0.005,
            },
        )
    else:
        _set(
            workflow,
            "Remesh",
            **{
                "resolution": 768,
                "sign_mode": "solid",
                "sign_mode.fill": 20.0,
                "sign_mode.qef": False,
                "band": 1.0,
                "project_back": 0.0,
                "smooth_iters": 20,
                "drop_small_components": 0.01,
            },
        )


def _find_id(workflow: Workflow, title: str) -> str | None:
    matches = [nid for nid, node in workflow.items() if node["_meta"]["title"] == title]
    return matches[0] if matches else None


def _find_node(workflow: Workflow, title: str) -> dict[str, Any] | None:
    node_id = _find_id(workflow, title)
    return workflow[node_id] if node_id is not None else None


def _set_if_present(workflow: Workflow, title: str, **inputs: object) -> None:
    if _find_id(workflow, title) is not None:
        _set(workflow, title, **inputs)


def _set(workflow: Workflow, title: str, **inputs: object) -> None:
    [node] = [node for node in workflow.values() if node["_meta"]["title"] == title]
    unknown = set(inputs) - set(node["inputs"])
    if unknown:
        raise ValueError(f"node '{title}' has no input named {', '.join(sorted(unknown))}")
    node["inputs"].update(inputs)
