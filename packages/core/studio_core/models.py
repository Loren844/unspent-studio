"""Catalogue of the image and video models the studio can drive."""

from dataclasses import dataclass
from enum import StrEnum


class ImageModel(StrEnum):
    FLUX2_KLEIN = "flux2-klein-4b"
    QWEN_IMAGE = "qwen-image-2512"


class ImageModelChoice(StrEnum):
    """What a project asks for: one model, or the one that suits its preset."""

    RECOMMENDED = "recommended"
    FLUX2_KLEIN = ImageModel.FLUX2_KLEIN.value
    QWEN_IMAGE = ImageModel.QWEN_IMAGE.value


class VideoModel(StrEnum):
    WAN22 = "wan2.2-i2v-14b"
    LTX25 = "ltx-2.5"


@dataclass(frozen=True, slots=True)
class ImageModelSpec:
    label: str
    license: str
    summary: str
    width: int
    height: int
    """The vertical size the model draws best. Clips and exports crop it to 9:16."""


IMAGE_MODELS: dict[ImageModel, ImageModelSpec] = {
    ImageModel.FLUX2_KLEIN: ImageModelSpec(
        label="FLUX.2 klein 4B",
        license="Apache-2.0",
        summary="The fastest one. Good at close-ups and clean drawings.",
        width=1088,
        height=1920,
    ),
    ImageModel.QWEN_IMAGE: ImageModelSpec(
        label="Qwen-Image 2512",
        license="Apache-2.0",
        summary="Follows detailed prompts more closely. Slower to start.",
        width=928,
        height=1664,
    ),
}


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
