"""Typed access to the official `colab` command line tool."""

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from colab_cli.state import SessionState, StateStore
from studio_core.compute.base import ComputeError, Gpu, GpuUnavailableError
from studio_core.errors import MissingToolError

_SESSION_LINE = re.compile(r"^\[(?P<name>[^\]]+)\] (?P<endpoint>\S+) \| Hardware: (?P<gpu>\S+)")
_REFUSED_SIGNS = ("Allocation refused", "Backend rejected accelerator")
_NO_CAPACITY_SIGN = "Backend returned HTTP 503"
_UNCERTAIN_SIGNS = ("Backend returned HTTP 50", "timed out")
_QUICK_SECONDS = 90
_ALLOCATE_SECONDS = 420
_ALLOCATE_ENVIRONMENT = {
    # The tool repeats a request that timed out. A refusal of the second one would then hide a VM
    # created by the first. With a single request, a refusal means that there is no VM.
    "COLAB_CLI_ASSIGN_RETRIES": "0",
    "COLAB_CLI_REQUEST_TIMEOUT": "300",
}


@dataclass(frozen=True, slots=True)
class Usage:
    balance: float
    units_per_hour: float
    assignments: int


@dataclass(frozen=True, slots=True)
class Session:
    name: str
    """`?` when the session was not created from this machine."""
    endpoint: str
    hardware: str


class ColabCommandError(ComputeError):
    """The `colab` command failed."""


class NotSignedInError(ColabCommandError):
    """No Google account is connected yet."""


class UncertainAllocationError(GpuUnavailableError):
    """Colab did not deliver the GPU, but may still have created the VM."""

    def __init__(self, message: str, *, hint: str = "", is_shortage: bool = False) -> None:
        super().__init__(message, hint=hint)
        self.is_shortage = is_shortage
        """Colab said that it has none, rather than not answering in time."""


def find_colab() -> str:
    """The `colab` program installed with the studio, or the one on PATH."""
    bundled = Path(sys.executable).with_name("colab")
    if bundled.is_file():
        return str(bundled)
    found = shutil.which("colab")
    if found is None:
        raise MissingToolError(
            "The Colab command line tool is not installed.",
            hint="Run `uv tool install google-colab-cli`.",
        )
    return found


class ColabCli:
    def __init__(self, program: str | None = None, sessions_file: Path | None = None) -> None:
        self._program = program
        self._sessions_file = sessions_file

    @property
    def program(self) -> str:
        if self._program is None:
            self._program = find_colab()
        return self._program

    def usage(self) -> Usage:
        output = self._run(["usage"])

        def number(label: str) -> float:
            match = re.search(rf"^{label}: ([\d.]+)", output, re.MULTILINE)
            if match is None:
                raise ColabCommandError(
                    f"`colab usage` did not report '{label}'.",
                    hint="A newer version of the tool may have changed its output.",
                )
            return float(match.group(1))

        return Usage(
            balance=number("Current balance"),
            units_per_hour=number("Usage rate"),
            assignments=int(number("Active assignments")),
        )

    def sessions(self) -> list[Session]:
        output = self._run(["sessions"])
        sessions = [
            Session(match["name"], match["endpoint"], match["gpu"])
            for line in output.splitlines()
            if (match := _SESSION_LINE.match(line))
        ]
        # An unreadable list must never be mistaken for "nothing is running".
        if not sessions and "No active sessions" not in output:
            raise ColabCommandError("`colab sessions` returned something unexpected.")
        return sessions

    def new(self, name: str, gpu: Gpu) -> None:
        try:
            self._run(
                ["new", "-s", name, "--gpu", gpu.value],
                timeout=_ALLOCATE_SECONDS,
                environment=_ALLOCATE_ENVIRONMENT,
            )
        except ColabCommandError as error:
            message = f"Colab has no {gpu} for this account right now."
            hint = (
                "Do not retry in a loop: Colab may block the account. The Colab page often has one "
                "when this tool does not. Connect a notebook to it there, then use --open-notebook."
            )
            if any(sign in error.message for sign in _REFUSED_SIGNS):
                raise GpuUnavailableError(message, hint=hint) from error
            if any(sign in error.message for sign in _UNCERTAIN_SIGNS):
                is_shortage = _NO_CAPACITY_SIGN in error.message
                raise UncertainAllocationError(
                    message, hint=hint, is_shortage=is_shortage
                ) from error
            raise

    def adopt(self, name: str, session: Session) -> None:
        """Give a name to a session opened in the browser, so that every command can use it.

        The tool has no command for this. Without an expiry date, it asks Colab for the address and
        token of the session the first time it is used.
        """
        path = None if self._sessions_file is None else str(self._sessions_file)
        StateStore(path).add(
            SessionState(
                name=name,
                token="",
                url="",
                endpoint=session.endpoint,
                variant="GPU",
                accelerator=session.hardware,
            )
        )

    def upload(self, name: str, source: Path, destination: str) -> None:
        self._run(["upload", "-s", name, str(source), destination])

    def start_cell(self, name: str, script: Path, log: Path) -> subprocess.Popen[bytes]:
        """Run a script in the notebook kernel without waiting for it."""
        with log.open("wb") as output:
            return subprocess.Popen(
                [self.program, "exec", "-s", name, "--timeout", "0", "-f", str(script)],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=output,
                start_new_session=True,
            )

    def stop(self, target: str) -> None:
        """Stop a session, given its name or its endpoint."""
        self._run(["stop", "-s", target])

    def _run(
        self,
        arguments: Sequence[str],
        timeout: float = _QUICK_SECONDS,
        environment: Mapping[str, str] | None = None,
    ) -> str:
        try:
            result = subprocess.run(
                [self.program, *arguments],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
                env={**os.environ, **(environment or {})},
                check=False,
                start_new_session=True,
            )
        except subprocess.TimeoutExpired as error:
            raise ColabCommandError(f"`colab {arguments[0]}` timed out.") from error
        if result.returncode == 0:
            return result.stdout
        detail = (result.stderr or result.stdout).strip()
        if _needs_sign_in(detail):
            raise NotSignedInError(
                "No Google account is connected to Colab.",
                hint="Run `colab sessions` in a terminal and follow the sign-in link.",
            )
        last_line = detail.splitlines()[-1] if detail else "no output"
        raise ColabCommandError(f"`colab {arguments[0]}` failed: {detail[-600:] or last_line}")


def _needs_sign_in(output: str) -> bool:
    signs = ("authoriz", "authentica", "credentials", "RefreshError", "EOFError", "401")
    return any(sign in output for sign in signs)
