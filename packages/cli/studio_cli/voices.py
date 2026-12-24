"""`unspent voices`: built-in voices and the user's own cloned ones."""

from pathlib import Path
from typing import Annotated

import typer
from rich.table import Table
from studio_core.schema import Language
from studio_voice.catalog import VOICES
from studio_voice.library import CONSENT_STATEMENT

from studio_cli.console import console, open_studio

voices_app = typer.Typer(no_args_is_help=True, help="List voices and clone your own.")


@voices_app.command(name="list")
def list_voices() -> None:
    """List every voice."""
    with open_studio() as studio:
        table = Table("id", "Language", "Description")
        for clone in studio.voices.list():
            table.add_row(clone.id, clone.language.value, f"{clone.name}, cloned")
        for voice in VOICES:
            table.add_row(voice.id, voice.language.value, voice.description)
        console.print(table)


@voices_app.command()
def add(
    recording: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="3 to 30 seconds of clean speech.")
    ],
    name: Annotated[str, typer.Option()],
    language: Annotated[Language, typer.Option()] = Language.ENGLISH,
    transcript: Annotated[
        str, typer.Option(help="What is said. Transcribed on this machine when left out.")
    ] = "",
) -> None:
    """Clone a voice. The recording never leaves this machine."""
    with open_studio() as studio:
        # No flag skips this question: consent has to be given by a person, every time.
        consent = typer.confirm(f"{CONSENT_STATEMENT}\nDo you confirm?")
        voice = studio.add_voice(
            recording, name=name, language=language, transcript=transcript, consent=consent
        )
        console.print(f"Added [bold]{voice.id}[/]. It understood: {voice.transcript}")


@voices_app.command()
def remove(voice_id: str) -> None:
    """Delete a cloned voice and its recording."""
    with open_studio() as studio:
        studio.voices.remove(voice_id)
        console.print("Removed.")
