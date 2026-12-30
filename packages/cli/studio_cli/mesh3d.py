"""CLI commands for 3D generation and 3D-print preparation (`unspent 3d ...`)."""

from dataclasses import replace
from pathlib import Path
from typing import Annotated

import typer
from rich.table import Table
from studio_core.compute.base import Gpu
from studio_core.compute.placeholder import draw_placeholder
from studio_core.mesh_schema import MeshProjectSettings, PrintConfig
from studio_core.models import (
    MeshModelChoice,
    MeshOutputMode,
    PrintBasePreset,
    PrintScalePreset,
    ViewSlot,
)
from studio_pipeline.jobs import Job, JobState
from studio_pipeline.mesh_pipeline import MeshQuote
from studio_pipeline.quotes import Approval
from studio_pipeline.settings import ProviderId, Settings
from studio_pipeline.studio import Studio

from studio_cli.console import console, open_studio

mesh3d_app = typer.Typer(
    no_args_is_help=True,
    help="Generate 3D models and D&D miniatures (Resin MSLA or FDM) from 1-4 photos.",
)

ModelId = Annotated[
    str, typer.Argument(metavar="MODEL", help="3D model id, see `unspent 3d list`.")
]
Yes = Annotated[bool, typer.Option("--yes", "-y", help="Approve the estimate without asking.")]
MaxUnits = Annotated[
    float | None, typer.Option(help="Stop at this many units. Default: 1.5 times the estimate.")
]
GpuChoice = Annotated[Gpu | None, typer.Option(help="Default: L4 (1024). Use A100 for 1536 HD.")]
OpenNotebook = Annotated[
    bool,
    typer.Option(
        "--open-notebook", help="Use the GPU you opened on the Colab page, and stop it at the end."
    ),
]


@mesh3d_app.command(name="new")
def new_model(
    title: str,
    mode: Annotated[MeshOutputMode, typer.Option(help="standard, print-resin, or print-fdm.")] = (
        MeshOutputMode.PRINT_RESIN
    ),
    model_choice: Annotated[MeshModelChoice, typer.Option("--model")] = MeshModelChoice.AUTO,
    sculpt_hd: Annotated[
        bool, typer.Option("--sculpt-hd", help="Add Direct3D-V3 1.1 SDF micro-sculpting (print).")
    ] = False,
) -> None:
    """Create a 3D model project."""
    with open_studio() as studio:
        created = studio.create_mesh_project(
            title, mode=mode, model_choice=model_choice, sculpt_hd=sculpt_hd
        )
        console.print(
            f"Created [bold]{created.project.id}[/]  "
            f"({created.project.mode.value}, engine: {created.project.resolved_model.value})"
        )


@mesh3d_app.command(name="list")
def list_models() -> None:
    """List 3D models."""
    with open_studio() as studio:
        ids = studio.meshes.ids()
        if not ids:
            console.print("No 3D models yet. Create one with `unspent 3d new`.")
            return
        table = Table(show_header=True, header_style="bold")
        table.add_column("ID")
        table.add_column("Title")
        table.add_column("Mode")
        table.add_column("Views")
        table.add_column("Mesh")
        table.add_column("Print STL/3MF")
        for model_id in ids:
            m = studio.meshes.load(model_id).project
            table.add_row(
                m.id,
                m.title,
                m.mode.value,
                str(len(m.views)),
                m.mesh.state.value,
                m.print_export.state.value,
            )
        console.print(table)


@mesh3d_app.command(name="show")
def show_model(model_id: ModelId) -> None:
    """Show settings, reference photos, mesh state, and Resin/FDM print diagnostics."""
    with open_studio() as studio:
        loaded = studio.meshes.load(model_id)
        m = loaded.project
        console.print(f"[bold]{m.title}[/] ({m.id})")
        console.print(
            f"Mode: [bold]{m.mode.value}[/]  |  Engine: [bold]{m.resolved_model.value}[/]  |  "
            f"Sculpt HD: {'on' if m.sculpt_hd else 'off'}"
        )
        views = ", ".join(f"{slot.value}={v.path}" for slot, v in m.views.items()) or "none"
        console.print(f"Views ({len(m.views)}/4): {views}")
        console.print(f"Mesh: {m.mesh.state.value} ({m.mesh.path or '-'})")
        if m.print_export.report is not None:
            r = m.print_export.report
            w, d, h = r.dimensions_mm
            console.print(
                f"Print ({r.printer.upper()}): {w:.1f} x {d:.1f} x {h:.1f} mm  |  "
                f"{r.volume_cm3:.2f} cm3 (~{r.estimated_weight_g:.1f} g)  |  "
                f"{'watertight' if r.watertight else 'needs repair'}  |  "
                f"overhangs {r.overhang_percent:.1f}%  |  thin-feature risk: {r.thin_feature_risk}"
            )
            if m.print_export.stl_path:
                console.print(f"  STL: {loaded.root / m.print_export.stl_path}")
            if m.print_export.threemf_path:
                console.print(f"  3MF: {loaded.root / m.print_export.threemf_path}")
            for warning in r.warnings:
                console.print(f"  [yellow]Warning:[/] {warning}")
            for tip in r.tips:
                console.print(f"  [dim]Tip:[/] {tip}")


@mesh3d_app.command(name="add-view")
def add_view(
    model_id: ModelId,
    slot: Annotated[ViewSlot, typer.Argument(help="front, left, back, or right.")],
    image: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
) -> None:
    """Attach a reference photo to a view slot (1-4 photos)."""
    with open_studio() as studio:
        loaded = studio.set_mesh_view(model_id, slot, image)
        console.print(
            f"Saved [bold]{slot.value}[/] view ({len(loaded.project.views)} view(s) -> "
            f"{loaded.project.resolved_model.value})."
        )


@mesh3d_app.command(name="settings")
def update_settings(
    model_id: ModelId,
    *,
    mode: Annotated[MeshOutputMode | None, typer.Option()] = None,
    model_choice: Annotated[MeshModelChoice | None, typer.Option("--model")] = None,
    sculpt_hd: Annotated[bool | None, typer.Option("--sculpt-hd/--no-sculpt-hd")] = None,
    scale: Annotated[PrintScalePreset | None, typer.Option()] = None,
    height_mm: Annotated[float | None, typer.Option()] = None,
    base: Annotated[PrintBasePreset | None, typer.Option()] = None,
    nozzle_mm: Annotated[float | None, typer.Option()] = None,
) -> None:
    """Update 3D generation or local print settings (scale, D&D base, Resin/FDM, nozzle)."""
    with open_studio() as studio:
        loaded = studio.meshes.load(model_id)
        cfg = loaded.project.print_config
        print_updates: dict[str, object] = {}
        if scale is not None:
            print_updates["scale_preset"] = scale
        if height_mm is not None:
            print_updates["height_mm"] = height_mm
            if scale is None:
                print_updates["scale_preset"] = PrintScalePreset.CUSTOM
        if base is not None:
            print_updates["base_preset"] = base
        if nozzle_mm is not None:
            print_updates["nozzle_mm"] = nozzle_mm
        new_print: PrintConfig | None = (
            cfg.model_copy(update=print_updates) if print_updates else None
        )
        updated = studio.edit_mesh_project(
            model_id,
            loaded.etag,
            MeshProjectSettings(
                mode=mode,
                model_choice=model_choice,
                sculpt_hd=sculpt_hd,
                print_config=new_print,
            ),
        )
        console.print(
            f"Updated [bold]{updated.project.id}[/] -> mode={updated.project.mode.value}, "
            f"engine={updated.project.resolved_model.value}"
        )


@mesh3d_app.command(name="render")
def render_model(
    model_id: ModelId,
    gpu: GpuChoice = None,
    yes: Yes = False,
    max_units: MaxUnits = None,
    open_notebook: OpenNotebook = False,
) -> None:
    """Quote and generate the 3D model on Colab (auto-prepares STL/3MF in print modes)."""
    with open_studio() as studio:
        quote = studio.quote_mesh(model_id, gpu)
        approval = _approve_mesh(quote, yes=yes, max_units=max_units, open_notebook=open_notebook)
        job = studio.start_mesh_render(model_id, approval)
        _follow_mesh(studio, job)


@mesh3d_app.command(name="print-prep")
def print_prep(model_id: ModelId) -> None:
    """Prepare or re-export STL, 3MF, and Resin/FDM printability diagnostics locally (0 CU)."""
    with open_studio() as studio:
        loaded = studio.prepare_mesh_print(model_id)
        report = loaded.project.print_export.report
        if report is None:
            return
        w, d, h = report.dimensions_mm
        console.print(
            f"[green]Prepared ({report.printer.upper()}, 0 CU):[/] "
            f"{w:.1f} x {d:.1f} x {h:.1f} mm, {report.volume_cm3:.2f} cm3 "
            f"(~{report.estimated_weight_g:.1f} g), "
            f"{'watertight' if report.watertight else 'check repairs'}"
        )
        if loaded.project.print_export.stl_path:
            console.print(f"STL: {loaded.root / loaded.project.print_export.stl_path}")
        if loaded.project.print_export.threemf_path:
            console.print(f"3MF: {loaded.root / loaded.project.print_export.threemf_path}")


@mesh3d_app.command(name="demo")
def demo_figurine(
    mode: Annotated[MeshOutputMode, typer.Option()] = MeshOutputMode.PRINT_RESIN,
) -> None:
    """Generate a simulated D&D adventurer miniature end-to-end with STL/3MF export (0 CU)."""
    settings = replace(Settings.from_environment(), provider=ProviderId.SIMULATED)
    with open_studio(settings) as studio:
        created = studio.create_mesh_project("D&D Paladin Miniature (Demo)", mode=mode)
        model_id = created.project.id
        sample_img = created.root / "demo-front.png"
        draw_placeholder(512, 512, 42, "D&D paladin hero miniature front view").save(sample_img)
        studio.set_mesh_view(model_id, ViewSlot.FRONT, sample_img)
        sample_img.unlink(missing_ok=True)
        quote = studio.quote_mesh(model_id, Gpu.L4)
        approval = Approval(quote_id=quote.id, gpu=quote.gpu, max_units=quote.suggested_max_units)
        job = studio.start_mesh_render(model_id, approval)
        _follow_mesh(studio, job)
        loaded = studio.meshes.load(model_id)
        console.print(f"Demo figurine ready: [bold]{model_id}[/]")
        if loaded.project.print_export.stl_path:
            console.print(f"  STL: {loaded.root / loaded.project.print_export.stl_path}")
        if loaded.project.print_export.threemf_path:
            console.print(f"  3MF: {loaded.root / loaded.project.print_export.threemf_path}")


def _approve_mesh(
    quote: MeshQuote, *, yes: bool, max_units: float | None, open_notebook: bool = False
) -> Approval:
    est = quote.estimate
    basis = "measured on this machine" if est.measured else "reference values"
    console.print(
        f"3D model ({quote.model.value}, {quote.view_count} view(s)) on {quote.gpu}: "
        f"about {est.minutes:g} min and {est.units:g} units ({basis})."
    )
    for note in est.notes:
        console.print(f"[dim]{note}[/]")
    limit = quote.suggested_max_units if max_units is None else max_units
    approval = Approval(
        quote_id=quote.id, gpu=quote.gpu, max_units=limit, open_notebook=open_notebook
    )
    question = f"Start, and stop at {limit:g} units or {approval.max_minutes:g} minutes at most?"
    if not yes and not typer.confirm(question):
        raise typer.Exit(1)
    return approval


def _follow_mesh(studio: Studio, job: Job) -> Job:
    while not studio.wait(job, timeout=0.25):
        pass
    final = studio.mesh_job(job.project_id, job.id)
    if final.session is not None:
        s = final.session
        spent = "simulated" if s.simulated else "used"
        ending = "machine stopped" if s.stopped else "stop not confirmed"
        console.print(f"{s.gpu}: {s.units_used:.2f} units {spent}, {ending}.")
    if final.state is not JobState.DONE:
        console.print(f"[red]{final.state.value.capitalize()}:[/] {final.error or final.message}")
        raise typer.Exit(1)
    console.print(f"[green]{final.message}[/]")
    return final
