"""Terminal output shared by every command."""

import signal
from collections.abc import Iterator
from contextlib import contextmanager
from types import FrameType

import typer
from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn
from studio_core.errors import StudioError
from studio_pipeline.factory import build_studio
from studio_pipeline.jobs import Job, JobState
from studio_pipeline.quotes import Approval, Quote
from studio_pipeline.settings import Settings
from studio_pipeline.studio import Studio

from studio_cli import ffmpeg_build

console = Console(highlight=False)
_REFRESH_SECONDS = 0.25


class _StopSignals:
    """Turns the first stop signal into KeyboardInterrupt, and swallows all the next ones.

    A second Ctrl+C must never cut the release of a paid machine short. The signals are not set to
    SIG_IGN, because child processes would inherit that and then refuse to terminate.
    """

    def __init__(self) -> None:
        self.muted = False
        # A closed terminal or a plain `kill` must stop the machine just like Ctrl+C.
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(signum, self._handle)

    def _handle(self, signum: int, frame: FrameType | None) -> None:
        del signum, frame
        if not self.muted:
            self.muted = True
            raise KeyboardInterrupt


@contextmanager
def explained_errors() -> Iterator[None]:
    """Turns expected errors into a message and an exit code."""
    try:
        yield
    except StudioError as error:
        console.print(f"[red]Error:[/] {error.message}")
        if error.hint:
            console.print(error.hint)
        raise typer.Exit(1) from None


@contextmanager
def open_studio(settings: Settings | None = None) -> Iterator[Studio]:
    """A studio that turns expected errors into messages and always releases its machine."""
    signals = _StopSignals()
    ffmpeg_build.use_own_build()
    with explained_errors():
        studio = build_studio(settings)
        try:
            try:
                yield studio
            finally:
                signals.muted = True
        except KeyboardInterrupt:
            console.print("\nStopping. Waiting until the machine is released...")
            raise typer.Exit(130) from None
        finally:
            is_stopped = _close(studio)
        if not is_stopped:
            raise typer.Exit(1)


def _close(studio: Studio) -> bool:
    """False when a machine may still be running, once the user was told."""
    unconfirmed = studio.close()
    if unconfirmed:
        for problem in unconfirmed:
            console.print(f"[red]Machine:[/] {problem}")
        console.print("`unspent stop` checks again.")
    return not unconfirmed


def follow(studio: Studio, job: Job) -> Job:
    """Show the progress of a job until it ends. Exits with an error code when it fails."""
    columns = (
        TextColumn("{task.description}"),
        BarColumn(bar_width=30),
        TextColumn("{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
    )
    with Progress(*columns, console=console) as progress:
        row = progress.add_task(job.message, total=1.0)
        while not studio.wait(job, timeout=_REFRESH_SECONDS):
            current = studio.job(job.project_id, job.id)
            progress.update(row, description=current.message, completed=current.progress)
        final = studio.job(job.project_id, job.id)
        completed = 1.0 if final.state is JobState.DONE else final.progress
        progress.update(row, description=final.message, completed=completed)
    if final.session is not None:
        session = final.session
        spent = "simulated" if session.simulated else "used"
        ending = "machine stopped" if session.stopped else "stop not confirmed"
        console.print(f"{session.gpu}: {session.units_used:.2f} units {spent}, {ending}.")
    if final.state is not JobState.DONE:
        if final.session is not None and not final.session.stopped:
            # Closing the studio explains what is known about the machine, once.
            raise typer.Exit(1)
        console.print(f"[red]{final.state.value.capitalize()}:[/] {final.error or final.message}")
        raise typer.Exit(1)
    return final


def approve(
    quote: Quote, *, yes: bool, max_units: float | None, open_notebook: bool = False
) -> Approval:
    """Show what a render costs and get a decision."""
    estimate = quote.estimate
    basis = "measured on this machine" if estimate.measured else "reference values"
    count = len(quote.scene_ids)
    console.print(
        f"{count} {quote.kind.value} on {quote.gpu}: about {estimate.minutes:g} min and "
        f"{estimate.units:g} units ({basis})."
    )
    for note in estimate.notes:
        console.print(f"[dim]{note}[/]")
    limit = quote.suggested_max_units if max_units is None else max_units
    approval = Approval(
        quote_id=quote.id, gpu=quote.gpu, max_units=limit, open_notebook=open_notebook
    )
    if open_notebook:
        console.print(f"The {quote.gpu} notebook you opened in Colab is stopped at the end.")
    question = f"Start, and stop at {limit:g} units or {approval.max_minutes:g} minutes at most?"
    if not yes and not typer.confirm(question):
        raise typer.Exit(1)
    return approval
