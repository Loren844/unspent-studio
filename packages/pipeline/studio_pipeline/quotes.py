"""Cost quotes: the user approves an exact piece of work, not a button.

A quote id is a hash of everything about to be rendered. Paid calls must return it. If anyone
edited the storyboard after the quote, the ids differ and nothing is spent.
"""

import hashlib
import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path

from studio_core.compute.base import (
    ComputeProvider,
    Estimate,
    Gpu,
    SessionLimits,
    Task,
    VideoTask,
)
from studio_core.errors import ApprovalError, NotReadyError
from studio_core.models import VideoModel
from studio_core.rules import scenes_needing_keyframe, scenes_needing_video
from studio_core.schema import Project, Review

from studio_pipeline.tasks import image_task, video_task

DEFAULT_MAX_MINUTES = 120.0


class RenderKind(StrEnum):
    KEYFRAMES = "keyframes"
    VIDEOS = "videos"


@dataclass(frozen=True, slots=True)
class Quote:
    id: str
    kind: RenderKind
    gpu: Gpu
    scene_ids: tuple[str, ...]
    estimate: Estimate
    suggested_max_units: float


@dataclass(frozen=True, slots=True)
class Approval:
    """What the user agreed to."""

    quote_id: str
    gpu: Gpu
    max_units: float
    max_minutes: float = DEFAULT_MAX_MINUTES
    allow_fallback: bool = True
    """Switch to a smaller GPU, within the same limits, when the chosen one is unavailable."""
    open_notebook: bool = False
    """Take over the GPU the user opened on the Colab page, and stop it afterwards."""


def build_tasks(project: Project, root: Path, kind: RenderKind) -> list[Task]:
    if kind is RenderKind.KEYFRAMES:
        return [image_task(project, scene) for scene in scenes_needing_keyframe(project)]
    tasks = [video_task(project, root, scene) for scene in scenes_needing_video(project)]
    # Grouping by model avoids loading the same weights twice in one session.
    return [*sorted(tasks, key=lambda task: task.model)]


def require_tasks(project: Project, tasks: Sequence[Task], kind: RenderKind) -> None:
    if tasks:
        return
    if not project.scenes:
        raise NotReadyError("The storyboard is empty.", hint="Add at least one scene.")
    if kind is RenderKind.KEYFRAMES:
        raise NotReadyError("Every keyframe is already rendered.")
    waiting = [s.order for s in project.scenes if s.image.review is not Review.APPROVED]
    if waiting:
        scenes = ", ".join(str(order) for order in waiting)
        raise NotReadyError(
            f"No clip is ready to render. Keyframes not approved yet: scene {scenes}.",
            hint="Review the keyframes first.",
        )
    raise NotReadyError("Every clip is already rendered.")


def default_gpu(tasks: Sequence[Task]) -> Gpu:
    """The cheapest GPU that runs these models well."""
    needs_a100 = any(
        isinstance(task, VideoTask) and task.model is VideoModel.WAN22 for task in tasks
    )
    return Gpu.A100 if needs_a100 else Gpu.L4


def make_quote(
    provider: ComputeProvider, tasks: Sequence[Task], kind: RenderKind, gpu: Gpu
) -> Quote:
    estimate = provider.estimate(tasks, gpu)
    content = [provider.name, kind, gpu, [asdict(task) for task in tasks]]
    canonical = json.dumps(content, sort_keys=True, default=str)
    return Quote(
        id=hashlib.sha256(canonical.encode()).hexdigest()[:12],
        kind=kind,
        gpu=gpu,
        scene_ids=tuple(task.scene_id for task in tasks),
        estimate=estimate,
        suggested_max_units=float(math.ceil(estimate.units * 1.5)),
    )


def check_approval(quote: Quote, approval: Approval) -> SessionLimits:
    if approval.quote_id != quote.id:
        raise ApprovalError(
            "The work changed since this cost was approved. Nothing was started.",
            hint="Ask for a new estimate and approve it.",
        )
    # NaN fails every comparison and infinity passes them all: neither is a limit.
    for limit in (approval.max_units, approval.max_minutes):
        if not math.isfinite(limit) or limit <= 0:
            raise ApprovalError("The unit and time limits must be positive numbers.")
    if approval.max_units < quote.estimate.units:
        raise ApprovalError(
            f"The limit of {approval.max_units:g} units is below the estimate of "
            f"{quote.estimate.units:g}.",
            hint="Raise the limit or render fewer scenes.",
        )
    return SessionLimits(max_minutes=approval.max_minutes, max_units=approval.max_units)
