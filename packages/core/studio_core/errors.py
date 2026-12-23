"""Errors meant to be shown to the user: what happened, then what to do about it."""


class StudioError(Exception):
    """Base class for every expected failure."""

    def __init__(self, message: str, *, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        return f"{self.message} {self.hint}".strip()


class NotFoundError(StudioError):
    """The project, scene, job or voice does not exist."""


class InvalidProjectError(StudioError):
    """`project.json` cannot be read or breaks the format."""


class ConflictError(StudioError):
    """The project changed since the caller last read it."""


class NotReadyError(StudioError):
    """A step was requested before the steps it depends on."""


class ApprovalError(StudioError):
    """A paid step was requested without a valid cost approval."""


class MissingToolError(StudioError):
    """A program or model the step needs is not installed."""
