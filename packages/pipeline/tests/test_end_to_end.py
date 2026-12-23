from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image
from studio_core.media import ffmpeg, probe
from studio_core.schema import AssetState
from studio_pipeline.jobs import JobState
from studio_pipeline.quotes import RenderKind
from studio_pipeline.studio import Studio
from studio_testing import ToneVoice, finish, ready_for_videos, render

type MakeStudio = Callable[..., Studio]

pytestmark = pytest.mark.media


def test_a_storyboard_becomes_a_vertical_video(
    make_studio: MakeStudio, voice: ToneVoice, tmp_path: Path
) -> None:
    studio = make_studio()
    project_id = ready_for_videos(studio)
    videos = finish(studio, render(studio, project_id, RenderKind.VIDEOS))
    assert videos.state is JobState.DONE, videos.error
    export = finish(studio, studio.start_assembly(project_id))
    assert export.state is JobState.DONE, export.error

    loaded = studio.store.load(project_id)
    assert loaded.project.export.state is AssetState.DONE
    assert loaded.project.export.path is not None
    path = loaded.root / loaded.project.export.path
    info = probe(path)
    assert (info.width, info.height, info.fps) == (1080, 1920, 30)
    assert (info.video_codec, info.audio_codec) == ("h264", "aac")
    # Three scenes of five words, each with a 0.35 s tail.
    assert info.seconds == pytest.approx(3 * (5 * 0.3 + 0.35), abs=0.1)
    assert len(voice.spoken) == 3

    frame = tmp_path / "frame.png"
    ffmpeg(["-ss", "0.5", "-i", str(path), "-frames:v", "1", str(frame)])
    captions = Image.open(frame).convert("RGB").crop((100, 1150, 980, 1400))
    colors = captions.getcolors(maxcolors=1 << 24) or []
    assert any(min(color) > 245 for _, color in colors), "no white caption text in the frame"
