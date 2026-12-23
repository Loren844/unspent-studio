"""Catalogue of the image and video models the studio can drive."""

from dataclasses import dataclass
from enum import StrEnum


class ImageModel(StrEnum):
    FLUX2_KLEIN = "flux2-klein-4b"


class VideoModel(StrEnum):
    WAN22 = "wan2.2-i2v-14b"
    LTX25 = "ltx-2.5"


@dataclass(frozen=True, slots=True)
class VideoModelSpec:
    label: str
    license: str
    fps: int
    frame_step: int
    """Models only accept `n * frame_step + 1` frames."""
    max_frames: int

    @property
    def max_seconds(self) -> float:
        return self.max_frames / self.fps

    def frames_for(self, seconds: float) -> int:
        """Smallest accepted frame count covering `seconds`, capped at the model maximum."""
        steps = -(-max(0, round(seconds * self.fps) - 1) // self.frame_step)
        return min(max(1, steps) * self.frame_step + 1, self.max_frames)


VIDEO_MODELS: dict[VideoModel, VideoModelSpec] = {
    VideoModel.WAN22: VideoModelSpec(
        label="Wan 2.2 I2V 14B",
        license="Apache-2.0",
        fps=16,
        frame_step=4,
        max_frames=81,
    ),
    VideoModel.LTX25: VideoModelSpec(
        label="LTX-2.5",
        license="LTX Community License",
        fps=24,
        frame_step=8,
        max_frames=241,
    ),
}
