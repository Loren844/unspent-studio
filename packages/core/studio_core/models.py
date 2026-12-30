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


class ViewSlot(StrEnum):
    """Named camera slots around an object for single-image or multi-view 3D generation."""

    FRONT = "front"
    LEFT = "left"
    BACK = "back"
    RIGHT = "right"


class MeshOutputMode(StrEnum):
    """Target output profile: textured PBR asset or 3D-print-ready geometry (resin / FDM)."""

    STANDARD = "standard"
    PRINT_RESIN = "print-resin"
    PRINT_FDM = "print-fdm"

    @property
    def is_print(self) -> bool:
        return self is not MeshOutputMode.STANDARD


class MeshModelChoice(StrEnum):
    """What the user picks in the UI/CLI before the studio resolves single vs multi-view."""

    AUTO = "auto"
    PIXAL3D = "pixal3d"
    TRELLIS2 = "trellis2"


class MeshModel(StrEnum):
    """Concrete ComfyUI 3D workflows run on Colab."""

    PIXAL3D = "pixal3d"
    PIXAL3D_MV = "pixal3d-multiview"
    TRELLIS2 = "trellis2"
    PIXAL3D_PRINT = "pixal3d-print"
    PIXAL3D_MV_PRINT = "pixal3d-multiview-print"
    TRELLIS2_PRINT = "trellis2-print"
    PIXAL3D_SCULPT = "pixal3d-sculpt"
    PIXAL3D_MV_SCULPT = "pixal3d-multiview-sculpt"


class PrintScalePreset(StrEnum):
    """Common tabletop / D&D figurine heights, plus custom millimeter scale."""

    MINI_28 = "28mm"
    HERO_32 = "32mm"
    LARGE_50 = "50mm"
    HUGE_75 = "75mm"
    CUSTOM = "custom"


PRINT_SCALE_HEIGHTS_MM: dict[PrintScalePreset, float] = {
    PrintScalePreset.MINI_28: 28.0,
    PrintScalePreset.HERO_32: 32.0,
    PrintScalePreset.LARGE_50: 50.0,
    PrintScalePreset.HUGE_75: 75.0,
}


class PrintBasePreset(StrEnum):
    """Optional beveled round tabletop base welded beneath the model."""

    NONE = "none"
    BASE_25 = "25mm"
    BASE_50 = "50mm"
    BASE_75 = "75mm"


PRINT_BASE_DIAMETERS_MM: dict[PrintBasePreset, float] = {
    PrintBasePreset.BASE_25: 25.0,
    PrintBasePreset.BASE_50: 50.0,
    PrintBasePreset.BASE_75: 75.0,
}


@dataclass(frozen=True, slots=True)
class MeshModelSpec:
    label: str
    license: str
    summary: str
    multiview: bool
    textured: bool
    sculpt_hd: bool = False


MESH_MODELS: dict[MeshModel, MeshModelSpec] = {
    MeshModel.PIXAL3D: MeshModelSpec(
        label="Pixal3D (1 photo, PBR)",
        license="MIT + DINOv3",
        summary="Pixel-aligned 1:1 fidelity with full PBR textures from one image.",
        multiview=False,
        textured=True,
    ),
    MeshModel.PIXAL3D_MV: MeshModelSpec(
        label="Pixal3D Multi-View (2-4 photos, PBR)",
        license="MIT + DINOv3",
        summary="Fuses up to four views (front, left, back, right) into a PBR GLB.",
        multiview=True,
        textured=True,
    ),
    MeshModel.TRELLIS2: MeshModelSpec(
        label="TRELLIS.2 (1 photo, PBR)",
        license="MIT + DINOv3",
        summary="Canonical upright pose and thin/translucent surfaces with full PBR.",
        multiview=False,
        textured=True,
    ),
    MeshModel.PIXAL3D_PRINT: MeshModelSpec(
        label="Pixal3D Print (1 photo, geometry only)",
        license="MIT + DINOv3",
        summary="Skips textures for ~45% faster watertight geometry ready for slicing.",
        multiview=False,
        textured=False,
    ),
    MeshModel.PIXAL3D_MV_PRINT: MeshModelSpec(
        label="Pixal3D Multi-View Print (2-4 photos, geometry only)",
        license="MIT + DINOv3",
        summary="Multi-view watertight geometry without texture overhead.",
        multiview=True,
        textured=False,
    ),
    MeshModel.TRELLIS2_PRINT: MeshModelSpec(
        label="TRELLIS.2 Print (1 photo, geometry only)",
        license="MIT + DINOv3",
        summary="Canonical upright watertight mesh without texture overhead.",
        multiview=False,
        textured=False,
    ),
    MeshModel.PIXAL3D_SCULPT: MeshModelSpec(
        label="Pixal3D + Direct3D-V3 1.1 Sculpt HD (1 photo)",
        license="MIT + DINOv3",
        summary="Adds Direct3D-V3 1.1 SDF micro-sculpting for crisp resin miniature detail.",
        multiview=False,
        textured=False,
        sculpt_hd=True,
    ),
    MeshModel.PIXAL3D_MV_SCULPT: MeshModelSpec(
        label="Pixal3D Multi-View + Direct3D-V3 1.1 Sculpt HD (2-4 photos)",
        license="MIT + DINOv3",
        summary="Multi-view base mesh refined with Direct3D-V3 1.1 SDF sculpting.",
        multiview=True,
        textured=False,
        sculpt_hd=True,
    ),
}


def resolve_mesh_model(
    choice: MeshModelChoice,
    mode: MeshOutputMode,
    *,
    view_count: int,
    sculpt_hd: bool = False,
) -> MeshModel:
    """Pick the concrete ComfyUI workflow for the user's choice, mode and view count."""
    is_multiview = view_count > 1 and choice is not MeshModelChoice.TRELLIS2
    if mode.is_print:
        if sculpt_hd and choice is not MeshModelChoice.TRELLIS2:
            return MeshModel.PIXAL3D_MV_SCULPT if is_multiview else MeshModel.PIXAL3D_SCULPT
        if choice is MeshModelChoice.TRELLIS2:
            return MeshModel.TRELLIS2_PRINT
        return MeshModel.PIXAL3D_MV_PRINT if is_multiview else MeshModel.PIXAL3D_PRINT
    if choice is MeshModelChoice.TRELLIS2:
        return MeshModel.TRELLIS2
    return MeshModel.PIXAL3D_MV if is_multiview else MeshModel.PIXAL3D


def default_target_faces(mode: MeshOutputMode) -> int:
    """Sensible face budget per output mode."""
    if mode is MeshOutputMode.PRINT_RESIN:
        return 350_000
    if mode is MeshOutputMode.PRINT_FDM:
        return 150_000
    return 80_000
