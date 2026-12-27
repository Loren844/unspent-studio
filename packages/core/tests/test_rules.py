import pytest
from studio_core.errors import NotReadyError
from studio_core.models import IMAGE_MODELS, VIDEO_MODELS, ImageModel, ImageModelChoice, VideoModel
from studio_core.presets import image_model
from studio_core.rules import (
    apply_storyboard,
    reconcile,
    release_interrupted,
    review_keyframe,
    scenes_needing_video,
)
from studio_core.schema import (
    AssetState,
    CaptionStyle,
    PresetId,
    Project,
    Review,
    Scene,
    SceneDraft,
)
from studio_core.store import LoadedProject
from studio_core.timing import MAX_STRETCH, plan_clip, scene_seconds

DONE, PENDING = AssetState.DONE, AssetState.PENDING


def states(project: Project) -> list[tuple[AssetState, AssetState, AssetState]]:
    return [(s.voice.state, s.image.state, s.video.state) for s in project.scenes]


def test_an_unchanged_project_stays_finished(finished: LoadedProject) -> None:
    reconcile(finished.project, finished.root)
    assert states(finished.project) == [(DONE, DONE, DONE)] * 3
    assert finished.project.export.state is DONE


def test_an_image_prompt_edit_only_resets_that_scene(finished: LoadedProject) -> None:
    project = finished.project
    project.scenes[1].image_prompt = "Something else"
    reconcile(project, finished.root)
    assert states(project) == [(DONE, DONE, DONE), (DONE, PENDING, PENDING), (DONE, DONE, DONE)]
    assert project.scenes[1].image.review is Review.PENDING
    assert project.export.state is PENDING


def test_a_motion_prompt_edit_keeps_the_approved_keyframe(finished: LoadedProject) -> None:
    project = finished.project
    project.scenes[0].motion_prompt = "Tilt up"
    reconcile(project, finished.root)
    assert states(project)[0] == (DONE, DONE, PENDING)
    assert project.scenes[0].image.review is Review.APPROVED


def test_a_narration_edit_keeps_the_clip_until_its_length_is_known(
    finished: LoadedProject,
) -> None:
    project = finished.project
    project.scenes[0].narration = "Line one."
    reconcile(project, finished.root)
    assert states(project)[0] == (PENDING, DONE, DONE)


def test_a_preset_change_resets_images_but_not_voices(finished: LoadedProject) -> None:
    finished.project.preset = PresetId.ANIME
    reconcile(finished.project, finished.root)
    assert states(finished.project) == [(DONE, PENDING, PENDING)] * 3


def test_the_recommended_picture_model_follows_the_look(finished: LoadedProject) -> None:
    project = finished.project
    assert image_model(project) is ImageModel.QWEN_IMAGE
    project.preset = PresetId.ANIME
    assert image_model(project) is ImageModel.FLUX2_KLEIN
    project.image_model = ImageModelChoice.QWEN_IMAGE
    assert image_model(project) is ImageModel.QWEN_IMAGE


def test_choosing_the_model_already_recommended_keeps_the_pictures(
    finished: LoadedProject,
) -> None:
    finished.project.image_model = ImageModelChoice.QWEN_IMAGE
    reconcile(finished.project, finished.root)
    assert states(finished.project) == [(DONE, DONE, DONE)] * 3
    finished.project.image_model = ImageModelChoice.FLUX2_KLEIN
    reconcile(finished.project, finished.root)
    assert states(finished.project) == [(DONE, PENDING, PENDING)] * 3


def test_every_picture_model_can_be_chosen() -> None:
    models = {choice.value for choice in ImageModelChoice} - {"recommended"}
    assert models == {model.value for model in ImageModel}
    assert set(IMAGE_MODELS) == set(ImageModel)


def test_a_caption_change_only_resets_the_export(finished: LoadedProject) -> None:
    finished.project.captions = CaptionStyle.OFF
    reconcile(finished.project, finished.root)
    assert states(finished.project) == [(DONE, DONE, DONE)] * 3
    assert finished.project.export.state is PENDING


def test_a_deleted_file_is_rendered_again(finished: LoadedProject) -> None:
    path = finished.project.scenes[2].video.path
    assert path is not None
    (finished.root / path).unlink()
    reconcile(finished.project, finished.root)
    assert states(finished.project)[2] == (DONE, DONE, PENDING)


def test_reordering_scenes_only_resets_the_export(finished: LoadedProject) -> None:
    project = finished.project
    drafts = [
        SceneDraft(
            id=scene.id,
            narration=scene.narration,
            image_prompt=scene.image_prompt,
            motion_prompt=scene.motion_prompt,
        )
        for scene in reversed(project.scenes)
    ]
    apply_storyboard(project, drafts)
    reconcile(project, finished.root)
    assert [scene.id for scene in project.scenes] == ["s3", "s2", "s1"]
    assert states(project) == [(DONE, DONE, DONE)] * 3
    assert project.export.state is PENDING


def test_new_scenes_never_reuse_the_id_of_a_kept_scene(finished: LoadedProject) -> None:
    project = finished.project
    new = SceneDraft(narration="New", image_prompt="New")
    kept = SceneDraft(id="s1", narration="Line 1.", image_prompt="Pool 1", motion_prompt="Drift")
    apply_storyboard(project, [new, kept])
    assert [scene.id for scene in project.scenes] == ["s4", "s1"]


def test_rejecting_a_keyframe_changes_the_seed_and_blocks_the_clip(
    finished: LoadedProject,
) -> None:
    project = finished.project
    seed = project.scenes[0].seed
    review_keyframe(project, "s1", project.scenes[0].image.fingerprint or "", Review.REJECTED)
    assert project.scenes[0].seed != seed
    assert states(project)[0] == (DONE, PENDING, PENDING)
    assert project.scenes[0].image.review is Review.REJECTED


def test_a_keyframe_cannot_be_approved_before_it_exists() -> None:
    project = Project(id="p", title="P", scenes=[Scene(id="s1", order=1)])
    with pytest.raises(NotReadyError, match="no finished keyframe"):
        review_keyframe(project, "s1", "", Review.APPROVED)


def test_only_approved_keyframes_reach_the_video_step(finished: LoadedProject) -> None:
    project = finished.project
    for scene in project.scenes:
        scene.video.state = PENDING
    project.scenes[1].image.review = Review.PENDING
    assert [scene.id for scene in scenes_needing_video(project)] == ["s1", "s3"]


def test_interrupted_work_goes_back_to_pending(finished: LoadedProject) -> None:
    project = finished.project
    project.scenes[0].video.state = AssetState.RUNNING
    project.scenes[1].video.state = AssetState.QUEUED
    release_interrupted(project)
    assert [scene.video.state for scene in project.scenes] == [PENDING, PENDING, DONE]


def test_scene_length_follows_the_narration(finished: LoadedProject) -> None:
    scene = finished.project.scenes[0]
    scene.voice.media_seconds = 3.0
    assert scene_seconds(scene) == 3.35
    scene.duration_seconds = 4.5
    assert scene_seconds(scene) == 4.5


@pytest.mark.parametrize("model", list(VideoModel))
@pytest.mark.parametrize("narration", [0.4, 2.0, 4.9])
def test_a_clip_always_covers_its_scene(
    finished: LoadedProject, model: VideoModel, narration: float
) -> None:
    scene = finished.project.scenes[0]
    scene.video_model = model
    scene.voice.media_seconds = narration
    plan = plan_clip(scene)
    spec = VIDEO_MODELS[model]
    assert (plan.frames - 1) % spec.frame_step == 0
    assert plan.clip_seconds * plan.stretch >= plan.scene_seconds - 1e-6
    assert plan.stretch <= MAX_STRETCH


def test_a_scene_too_long_for_its_model_is_refused_with_advice(finished: LoadedProject) -> None:
    scene = finished.project.scenes[0]
    scene.voice.media_seconds = 8.0
    with pytest.raises(NotReadyError, match="Split the scene"):
        plan_clip(scene)
