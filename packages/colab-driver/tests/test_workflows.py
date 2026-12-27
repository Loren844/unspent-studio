import json
from pathlib import Path

import pytest
from studio_colab.estimates import Measurements, estimate, rate_key, setup_key, task_key
from studio_colab.workflows import WORKER, build_workflow
from studio_core.compute.base import Gpu, ImageTask, Task, VideoTask
from studio_core.models import ImageModel, VideoModel


def picture(model: ImageModel) -> ImageTask:
    return ImageTask("s1", model, "A pool", 1088, 1920, 7)


IMAGE = picture(ImageModel.FLUX2_KLEIN)


def clip(model: VideoModel) -> VideoTask:
    return VideoTask("s1", model, "Push in", Path("key.png"), frames=49, fps=24, seed=11)


TASKS: list[Task] = [
    *(picture(model) for model in ImageModel),
    *(clip(model) for model in VideoModel),
]


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.model.value)
@pytest.mark.parametrize("gpu", list(Gpu))
def test_task_values_reach_the_workflow(task: Task, gpu: Gpu) -> None:
    workflow = build_workflow(task, gpu, "uploaded.png")
    values = [value for node in workflow.values() for value in node["inputs"].values()]
    assert task.prompt in values
    assert task.seed in values
    if isinstance(task, VideoTask):
        assert "uploaded.png" in values
        assert "keyframe.png" not in values
        assert task.frames in values


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.model.value)
def test_every_link_points_to_an_existing_node(task: Task) -> None:
    workflow = build_workflow(task, Gpu.L4, "uploaded.png")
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
    workflow = build_workflow(task, Gpu.L4, "uploaded.png")
    loaded = {
        value
        for node in workflow.values()
        for value in node["inputs"].values()
        if isinstance(value, str) and value.endswith(".safetensors")
    }
    assert loaded == downloaded


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.model.value)
@pytest.mark.parametrize("gpu", list(Gpu))
def test_every_model_has_an_estimate(task: Task, gpu: Gpu, tmp_path: Path) -> None:
    assert estimate([task], gpu, Measurements(tmp_path / "none.json")).units > 0


def test_a_file_without_a_folder_says_where_it_goes() -> None:
    catalogue = json.loads((WORKER / "models.json").read_text())
    for source in (source for sources in catalogue.values() for source in sources):
        for name in source["files"]:
            assert source.get("folder") or Path(name).parent.name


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
