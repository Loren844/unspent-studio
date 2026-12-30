"""The versioned `model.json` format for 3D generation and 3D-print preparation."""

import hashlib
import json
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from studio_core.models import (
    PRINT_SCALE_HEIGHTS_MM,
    MeshModel,
    MeshModelChoice,
    MeshOutputMode,
    PrintBasePreset,
    PrintScalePreset,
    ViewSlot,
    default_target_faces,
    resolve_mesh_model,
)
from studio_core.schema import Asset, AssetState, Model, RelativePath, Slug, Title, utc_now

MESH_SCHEMA_VERSION: Literal[1] = 1
VIEW_ORDER: tuple[ViewSlot, ...] = (
    ViewSlot.FRONT,
    ViewSlot.LEFT,
    ViewSlot.BACK,
    ViewSlot.RIGHT,
)


class MeshViewInput(Model):
    """One uploaded reference photograph assigned to a camera direction."""

    path: RelativePath
    sha256: str


class PrintConfig(Model):
    """Local 3D-print preparation settings. Changing these costs 0 compute units."""

    scale_preset: PrintScalePreset = PrintScalePreset.HERO_32
    height_mm: Annotated[float, Field(ge=10.0, le=300.0)] = 32.0
    base_preset: PrintBasePreset = PrintBasePreset.BASE_25
    base_height_mm: Annotated[float, Field(ge=1.5, le=10.0)] = 3.0
    nozzle_mm: Annotated[float, Field(ge=0.1, le=1.0)] = 0.4
    """Used in FDM mode to assess thin features and layer recommendations."""
    remove_floating_islands: bool = True
    flatten_bottom: bool = True

    @model_validator(mode="after")
    def _sync_preset_height(self) -> "PrintConfig":
        preset_height = PRINT_SCALE_HEIGHTS_MM.get(self.scale_preset)
        if preset_height is not None and self.height_mm != preset_height:
            object.__setattr__(self, "height_mm", preset_height)
        return self


class MeshPrintReport(Model):
    """Printability diagnostics calculated locally for resin (MSLA) or FDM slicers."""

    printer: Literal["resin", "fdm"]
    watertight: bool
    triangle_count: Annotated[int, Field(ge=0)]
    vertex_count: Annotated[int, Field(ge=0)]
    dimensions_mm: tuple[float, float, float]
    volume_cm3: Annotated[float, Field(ge=0.0)]
    estimated_weight_g: Annotated[float, Field(ge=0.0)]
    open_edges: Annotated[int, Field(ge=0)]
    non_manifold_edges: Annotated[int, Field(ge=0)]
    removed_islands: Annotated[int, Field(ge=0)]
    overhang_percent: Annotated[float, Field(ge=0.0, le=100.0)]
    thin_feature_risk: Literal["low", "medium", "high"]
    recommended_nozzle_mm: float | None = None
    warnings: list[str] = Field(default_factory=list)
    tips: list[str] = Field(default_factory=list)


class PrintExportAsset(Model):
    """Local print-ready outputs (.stl, .3mf, scaled preview .glb) and diagnostics."""

    state: AssetState = AssetState.PENDING
    stl_path: RelativePath | None = None
    threemf_path: RelativePath | None = None
    preview_glb_path: RelativePath | None = None
    fingerprint: str | None = None
    report: MeshPrintReport | None = None
    error: str | None = None


class MeshProject(Model):
    schema_version: Literal[1] = MESH_SCHEMA_VERSION
    revision: Annotated[int, Field(ge=0)] = 0
    id: Slug
    title: Title
    mode: MeshOutputMode = MeshOutputMode.PRINT_RESIN
    model_choice: MeshModelChoice = MeshModelChoice.AUTO
    sculpt_hd: bool = False
    """Run native Direct3D-V3 1.1 SDF micro-sculpt refinement after the base shape (print modes)."""
    remove_background: bool = True
    target_faces: Annotated[int, Field(ge=5_000, le=1_000_000)] = 350_000
    texture_size: Literal[1024, 2048, 4096] = 2048
    seed: Annotated[int, Field(ge=0, lt=2**32)] = 42
    views: dict[ViewSlot, MeshViewInput] = Field(default_factory=dict)
    print_config: PrintConfig = Field(default_factory=PrintConfig)
    mesh: Asset = Field(default_factory=Asset)
    print_export: PrintExportAsset = Field(default_factory=PrintExportAsset)
    created_at: AwareDatetime = Field(default_factory=utc_now)
    updated_at: AwareDatetime = Field(default_factory=utc_now)

    @property
    def resolved_model(self) -> MeshModel:
        return resolve_mesh_model(
            self.model_choice,
            self.mode,
            view_count=max(1, len(self.views)),
            sculpt_hd=self.sculpt_hd,
        )

    @property
    def ordered_views(self) -> list[tuple[ViewSlot, MeshViewInput]]:
        return [(slot, self.views[slot]) for slot in VIEW_ORDER if slot in self.views]


class MeshProjectSettings(Model):
    """Editable fields of a 3D model project. Omitted fields keep their value."""

    title: Title | None = None
    mode: MeshOutputMode | None = None
    model_choice: MeshModelChoice | None = None
    sculpt_hd: bool | None = None
    remove_background: bool | None = None
    target_faces: Annotated[int | None, Field(ge=5_000, le=1_000_000)] = None
    texture_size: Literal[1024, 2048, 4096] | None = None
    seed: Annotated[int | None, Field(ge=0, lt=2**32)] = None
    print_config: PrintConfig | None = None


def _digest(payload: object) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def mesh_fingerprint(project: MeshProject) -> str:
    """Hash of everything that affects the Colab GPU mesh render."""
    return _digest(
        {
            "model": project.resolved_model.value,
            "textured": not project.mode.is_print,
            "sculpt_hd": project.sculpt_hd and project.mode.is_print,
            "remove_background": project.remove_background,
            "target_faces": project.target_faces,
            "texture_size": project.texture_size if not project.mode.is_print else 0,
            "seed": project.seed,
            "views": {slot.value: view.sha256 for slot, view in project.ordered_views},
        }
    )


def print_export_fingerprint(project: MeshProject) -> str:
    """Hash of the raw mesh + local print preparation settings (0 CU)."""
    return _digest(
        {
            "mesh_fingerprint": project.mesh.fingerprint or "",
            "mesh_path": project.mesh.path or "",
            "mode": project.mode.value,
            "print_config": project.print_config.model_dump(mode="json"),
        }
    )


def apply_mesh_settings(project: MeshProject, settings: MeshProjectSettings) -> None:
    """Update project fields and mark outdated print exports without losing a paid GLB."""
    previous_mode = project.mode
    if settings.title is not None:
        project.title = settings.title
    if settings.mode is not None:
        project.mode = settings.mode
        if (
            settings.target_faces is None
            and settings.mode is not previous_mode
            and project.mesh.state is not AssetState.DONE
        ):
            project.target_faces = default_target_faces(settings.mode)
        if not settings.mode.is_print and settings.sculpt_hd is None:
            project.sculpt_hd = False
    if settings.model_choice is not None:
        project.model_choice = settings.model_choice
    if settings.sculpt_hd is not None:
        project.sculpt_hd = settings.sculpt_hd and project.mode.is_print
    if settings.remove_background is not None:
        project.remove_background = settings.remove_background
    if settings.target_faces is not None:
        project.target_faces = settings.target_faces
    if settings.texture_size is not None:
        project.texture_size = settings.texture_size
    if settings.seed is not None:
        project.seed = settings.seed
    if settings.print_config is not None:
        project.print_config = settings.print_config
    reconcile_mesh(project)


def reconcile_mesh(project: MeshProject, *, keep_simulated: bool = True) -> None:
    """Keep any paid GLB on disk while marking stale local print exports for 0-CU refresh."""
    if project.mesh.state is AssetState.DONE and project.mesh.simulated and not keep_simulated:
        project.mesh = Asset()
    if project.print_export.state is AssetState.DONE and (
        project.mesh.state is not AssetState.DONE
        or not project.mode.is_print
        or project.print_export.fingerprint != print_export_fingerprint(project)
    ):
        project.print_export = PrintExportAsset()


def mesh_needs_render(project: MeshProject) -> bool:
    return ViewSlot.FRONT in project.views and (
        project.mesh.state is not AssetState.DONE
        or project.mesh.fingerprint != mesh_fingerprint(project)
    )
