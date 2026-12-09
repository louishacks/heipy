"""Error types raised by the Heipy runtime."""

from __future__ import annotations

from typing import Any


class HeipyError(Exception):
    """Base class for all runtime errors."""


class SkillError(HeipyError):
    """A skill could not be loaded or is invalid."""

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        self.errors = errors or [message]
        super().__init__(message if not errors else f"{message}: " + "; ".join(errors))


class SkillNotFoundError(HeipyError):
    """No skill with the requested name is registered."""


class InputValidationError(HeipyError):
    """Inputs do not match the skill or tool input schema."""


class ToolError(HeipyError):
    """A tool failed, or is unknown, or is not allowed."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        self.retryable = retryable
        super().__init__(message)


class OutputValidationError(HeipyError):
    """A tool or model output does not match its declared schema."""

    def __init__(self, message: str, *, rejected: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.rejected = rejected or []  # generated texts a check rejected


class WorkflowError(HeipyError):
    """A workflow definition or reference is invalid."""


class ModelError(HeipyError):
    """The model provider failed or returned an unusable response."""

    def __init__(
        self, message: str, *, retryable: bool = False, status_code: int | None = None
    ) -> None:
        self.retryable = retryable
        self.status_code = status_code
        super().__init__(message)


class StructuredOutputError(ModelError):
    """The model did not return valid structured output after the allowed repairs."""
