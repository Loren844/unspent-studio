"""How much finished video a unit balance is worth."""

import math
from dataclasses import dataclass
from pathlib import Path

from studio_core.compute.base import ComputeProvider, Gpu, ImageTask, VideoTask
from studio_core.models import IMAGE_MODELS, VIDEO_MODELS, ImageModel, VideoModel

SHORT_SECONDS = 30
_SCENES = 7
"""Seconds of video depend on how they are batched, so the count is made in whole typical shorts."""


@dataclass(frozen=True, slots=True)
class Capacity:
    clips_gpu: Gpu
    units_per_short: float
    video_seconds: int
    """A multiple of `SHORT_SECONDS`. Zero when the balance does not cover one short."""


def capacities(provider: ComputeProvider, balance: float) -> tuple[Capacity, ...]:
    """What `balance` covers with clips on each GPU, when no picture or clip is made twice."""
    picture = IMAGE_MODELS[ImageModel.QWEN_IMAGE]
    model = VideoModel.WAN22
    spec = VIDEO_MODELS[model]
    frames = spec.frames_for(SHORT_SECONDS / _SCENES)
    ids = [str(number) for number in range(_SCENES)]
    pictures = [
        ImageTask(id_, ImageModel.QWEN_IMAGE, "", picture.width, picture.height, 0) for id_ in ids
    ]
    clips = [VideoTask(id_, model, "", Path(), frames, spec.fps, 0) for id_ in ids]
    # Keyframes and clips are two sessions, because the user reviews the pictures in between.
    pictures_units = provider.estimate(pictures, Gpu.L4).units
    found = []
    for gpu in (Gpu.L4, Gpu.A100):
        units = pictures_units + provider.estimate(clips, gpu).units
        shorts = math.floor(max(balance, 0) / units)
        found.append(Capacity(gpu, round(units, 2), shorts * SHORT_SECONDS))
    return tuple(found)
