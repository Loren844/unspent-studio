"""Visual presets. A preset adds a consistent look to every prompt of a project."""

from dataclasses import dataclass

from studio_core.schema import CaptionStyle, PresetId


@dataclass(frozen=True, slots=True)
class Preset:
    name: str
    summary: str
    image_style: str
    motion_style: str
    captions: CaptionStyle
    voice: str
    """Default English voice."""


PRESETS: dict[PresetId, Preset] = {
    PresetId.CINEMATIC: Preset(
        name="Cinematic",
        summary="Film stills with directional light and slow camera moves.",
        image_style=(
            "Cinematic film still, anamorphic lens, shallow depth of field, motivated directional "
            "light, restrained color grade, fine film grain."
        ),
        motion_style="Slow, deliberate camera move. Natural, physically plausible motion.",
        captions=CaptionStyle.CLEAN,
        voice="am-michael",
    ),
    PresetId.IMMERSIVE_POV: Preset(
        name="Immersive POV",
        summary="First-person view, as if the viewer were there.",
        image_style=(
            "First-person point of view at eye level, wide lens, hands sometimes visible at the "
            "edge of the frame, natural light, realistic detail."
        ),
        motion_style="Handheld first-person movement with a subtle walking sway.",
        captions=CaptionStyle.POP,
        voice="af-heart",
    ),
    PresetId.HORROR_MYSTERY: Preset(
        name="Horror / Mystery",
        summary="Low light, fog and things left half unseen.",
        image_style=(
            "Low-key horror photograph, deep shadows, single cold light source, fog, desaturated "
            "teal and black palette, unsettling negative space."
        ),
        motion_style="Very slow creeping push-in. Minimal movement, drifting fog.",
        captions=CaptionStyle.CLEAN,
        voice="am-onyx",
    ),
    PresetId.ANIME: Preset(
        name="Anime",
        summary="Hand-painted backgrounds and expressive characters.",
        image_style=(
            "Japanese animation key frame, clean line art, cel shading, painted background, "
            "vivid sky, expressive characters."
        ),
        motion_style="Smooth 2D animation, wind in hair and cloth, gentle parallax pan.",
        captions=CaptionStyle.POP,
        voice="af-bella",
    ),
    PresetId.PRODUCT_UGC: Preset(
        name="Product / UGC",
        summary="Bright phone-style shots that keep the product in focus.",
        image_style=(
            "Authentic smartphone photo, bright window light, tidy real home, product in sharp "
            "focus, true-to-life colors."
        ),
        motion_style="Casual handheld phone shot, small natural movements.",
        captions=CaptionStyle.POP,
        voice="af-sarah",
    ),
}
