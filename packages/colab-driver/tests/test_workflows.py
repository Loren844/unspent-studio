import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from studio_colab.estimates import Measurements, estimate, rate_key, setup_key, task_key
from studio_colab.workflows import WORKER, build_workflow
from studio_core.compute.base import Gpu, ImageTask, MeshTask, Task, VideoTask
from studio_core.models import ImageModel, MeshModel, MeshOutputMode, VideoModel


def picture(model: ImageModel) -> ImageTask:
    return ImageTask("s1", model, "A pool", 1088, 1920, 7)


IMAGE = picture(ImageModel.FLUX2_KLEIN)


def clip(model: VideoModel) -> VideoTask:
    return VideoTask("s1", model, "Push in", Path("key.png"), frames=49, fps=24, seed=11)


def mesh(model: MeshModel) -> MeshTask:
    is_mv = "multiview" in model.value
    views = (
        (("front", Path("f.png")), ("left", Path("l.png")), ("back", Path("b.png")))
        if is_mv
        else (("front", Path("f.png")),)
    )
    mode = (
        MeshOutputMode.PRINT_RESIN
        if ("print" in model.value or "sculpt" in model.value)
        else MeshOutputMode.STANDARD
    )
    return MeshTask(
        scene_id="m1",
        model=model,
        views=views,
        mode=mode,
        seed=42,
        target_faces=180_000,
        texture_size=2048,
        remove_background=True,
    )


def _uploaded_for(task: Task) -> str | dict[str, str]:
    if isinstance(task, MeshTask):
        return {slot: f"uploaded_{slot}.png" for slot, _ in task.views}
    return "uploaded.png"


TASKS: list[Task] = [
    *(picture(model) for model in ImageModel),
    *(clip(model) for model in VideoModel),
    *(mesh(model) for model in MeshModel),
]


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.model.value)
@pytest.mark.parametrize("gpu", list(Gpu))
def test_task_values_reach_the_workflow(task: Task, gpu: Gpu) -> None:
    workflow = build_workflow(task, gpu, _uploaded_for(task))
    values = [value for node in workflow.values() for value in node["inputs"].values()]
    assert task.seed in values
    if isinstance(task, (ImageTask, VideoTask)):
        assert task.prompt in values
    if isinstance(task, VideoTask):
        assert "uploaded.png" in values
        assert "keyframe.png" not in values
        assert task.frames in values
    if isinstance(task, MeshTask):
        assert "uploaded_front.png" in values
        assert task.target_faces in values
        expected_res = 1024 if gpu is Gpu.L4 else 1536
        upsample = next(n for n in workflow.values() if n["_meta"]["title"] == "Shape upsample")
        assert upsample["inputs"]["target_resolution"] == expected_res


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.model.value)
def test_every_link_points_to_an_existing_node(task: Task) -> None:
    workflow = build_workflow(task, Gpu.L4, _uploaded_for(task))
    for node in workflow.values():
        for value in node["inputs"].values():
            if isinstance(value, list):
                assert value[0] in workflow


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.model.value)
def test_every_model_file_a_workflow_loads_is_downloaded(task: Task) -> None:
    catalogue = json.loads((WORKER / "models.json").read_text())
    downloaded = {
        Path(name).name for source in catalogue[task.model.value] for name in source["files"]
    }
    loaded_a100 = {
        value
        for node in build_workflow(task, Gpu.A100, _uploaded_for(task)).values()
        for value in node["inputs"].values()
        if isinstance(value, str) and value.endswith(".safetensors")
    }
    loaded_l4 = {
        value
        for node in build_workflow(task, Gpu.L4, _uploaded_for(task)).values()
        for value in node["inputs"].values()
        if isinstance(value, str) and value.endswith(".safetensors")
    }
    assert loaded_a100 == downloaded
    assert loaded_l4 <= downloaded


def test_multiview_prunes_missing_view_slots_cleanly() -> None:
    two_view_task = MeshTask(
        scene_id="m2",
        model=MeshModel.PIXAL3D_MV_SCULPT,
        views=(("front", Path("f.png")), ("back", Path("b.png"))),
        mode=MeshOutputMode.PRINT_FDM,
        seed=7,
        target_faces=120_000,
        texture_size=2048,
        remove_background=False,
    )
    workflow = build_workflow(two_view_task, Gpu.L4, {"front": "u_f.png", "back": "u_b.png"})
    titles = {node["_meta"]["title"] for node in workflow.values()}
    assert {"Front view", "Back view"} <= titles
    assert "Left view" not in titles
    assert "Right view" not in titles
    cond = next(n for n in workflow.values() if n["_meta"]["title"] == "Conditioning")
    assert "front" in cond["inputs"] and "back" in cond["inputs"]
    assert "left" not in cond["inputs"] and "right" not in cond["inputs"]
    sculpt_cond = next(n for n in workflow.values() if n["_meta"]["title"] == "Sculpt conditioning")
    assert "front_image" in sculpt_cond["inputs"] and "back_image" in sculpt_cond["inputs"]
    assert "left_image" not in sculpt_cond["inputs"] and "right_image" not in sculpt_cond["inputs"]
    remesh = next(n for n in workflow.values() if n["_meta"]["title"] == "Remesh")
    assert remesh["inputs"]["resolution"] == 512
    assert remesh["inputs"]["sign_mode"] == "solid"
    assert remesh["inputs"]["sign_mode.fill"] == 12.0
    assert remesh["inputs"]["sign_mode.qef"] is False
    assert remesh["inputs"]["smooth_iters"] == 4
    decimate = next(n for n in workflow.values() if n["_meta"]["title"] == "Decimate")
    assert decimate["inputs"]["placement_mode"] == "midpoint"
    sw = next(n for n in workflow.values() if n["_meta"]["title"] == "Remove background front")
    assert sw["inputs"]["switch"] is False


def test_sculpt_uses_1536_on_a100_and_prunes_to_1024_on_l4() -> None:
    sculpt_task = MeshTask(
        scene_id="m3",
        model=MeshModel.PIXAL3D_SCULPT,
        views=(("front", Path("f.png")),),
        mode=MeshOutputMode.PRINT_RESIN,
        seed=10,
        target_faces=350_000,
        texture_size=2048,
        remove_background=True,
    )
    wf_a100 = build_workflow(sculpt_task, Gpu.A100, {"front": "u_f.png"})
    titles_a100 = {n["_meta"]["title"] for n in wf_a100.values()}
    assert "Sculpt 1536 sample" in titles_a100
    remesh_a100 = next(n for n in wf_a100.values() if n["_meta"]["title"] == "Remesh")
    assert remesh_a100["inputs"]["resolution"] == 1024
    assert remesh_a100["inputs"]["band"] == 1.0
    assert remesh_a100["inputs"]["project_back"] == 0.0
    assert remesh_a100["inputs"]["smooth_iters"] == 0
    decimate_a100 = next(n for n in wf_a100.values() if n["_meta"]["title"] == "Decimate")
    assert decimate_a100["inputs"]["target_face_count"] == 350_000

    wf_l4 = build_workflow(sculpt_task, Gpu.L4, {"front": "u_f.png"})
    titles_l4 = {n["_meta"]["title"] for n in wf_l4.values()}
    assert "Sculpt 1536 sample" not in titles_l4
    sample_1024_id = next(
        nid for nid, n in wf_l4.items() if n["_meta"]["title"] == "Sculpt 1024 sample"
    )
    decode_l4 = next(n for n in wf_l4.values() if n["_meta"]["title"] == "Decode sculpt")
    assert decode_l4["inputs"]["samples"] == [sample_1024_id, 0]


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.model.value)
@pytest.mark.parametrize("gpu", list(Gpu))
def test_every_model_has_an_estimate(task: Task, gpu: Gpu, tmp_path: Path) -> None:
    assert estimate([task], gpu, Measurements(tmp_path / "none.json")).units > 0


def test_a_file_without_a_folder_says_where_it_goes() -> None:
    catalogue = json.loads((WORKER / "models.json").read_text())
    for source in (source for sources in catalogue.values() for source in sources):
        for name in source["files"]:
            assert source.get("folder") or Path(name).parent.name


def test_sessions_that_measure_at_the_same_time_keep_every_sample(tmp_path: Path) -> None:
    path = tmp_path / "measurements.json"
    keys = [f"key-{number}" for number in range(4)]
    with ThreadPoolExecutor(len(keys)) as pool:
        for added in [pool.submit(Measurements(path).add, key, 1) for key in keys * 10]:
            added.result()
    assert json.loads(path.read_text()) == {key: [1] * 10 for key in keys}


def test_a_damaged_measurements_file_is_replaced(tmp_path: Path) -> None:
    path = tmp_path / "measurements.json"
    path.write_text('{"L4/units')
    measurements = Measurements(path)
    assert estimate([IMAGE], Gpu.L4, measurements).units > 0
    measurements.add(rate_key(Gpu.L4), 2.0)
    assert measurements.median(rate_key(Gpu.L4)) == 2.0


def test_estimates_use_measurements_once_they_exist(tmp_path: Path) -> None:
    measurements = Measurements(tmp_path / "measurements.json")
    first = estimate([IMAGE] * 8, Gpu.L4, measurements)
    assert not first.measured
    assert "does not publish" in first.notes[-1]

    measurements.add(rate_key(Gpu.L4), 2.0)
    measurements.add(setup_key(Gpu.L4, ["flux2-klein-4b"]), 200)
    measurements.add(task_key(IMAGE, Gpu.L4), 5)
    later = estimate([IMAGE] * 8, Gpu.L4, Measurements(tmp_path / "measurements.json"))
    assert later.measured
    assert later.minutes == 4.0
    assert later.units == pytest.approx(240 / 3600 * 2, abs=0.01)
