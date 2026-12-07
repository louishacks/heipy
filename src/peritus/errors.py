"""Error types raised by the Peritus runtime."""

from __future__ import annotations

from typing import Any


class PeritusError(Exception):
    """Base class for all runtime errors."""


class SkillError(PeritusError):
    """A skill could not be loaded or is invalid."""

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        self.errors = errors or [message]
        super().__init__(message if not errors else f"{message}: " + "; ".join(errors))


class SkillNotFoundError(PeritusError):
    """No skill with the requested name is registered."""


class InputValidationError(PeritusError):
    """Inputs do not match the skill or tool input schema."""


class ToolError(PeritusError):
    """A tool failed, or is unknown, or is not allowed."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        self.retryable = retryable
        super().__init__(message)


class OutputValidationError(PeritusError):
    """A tool or model output does not match its declared schema."""

    def __init__(self, message: str, *, rejected: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.rejected = rejected or []  # generated texts a check rejected


class WorkflowError(PeritusError):
    """A workflow definition or reference is invalid."""


class ModelError(PeritusError):
    """The model provider failed or returned an unusable response."""

    def __init__(
        self, message: str, *, retryable: bool = False, status_code: int | None = None
    ) -> None:
        self.retryable = retryable
        self.status_code = status_code
        super().__init__(message)


class StructuredOutputError(ModelError):
    """The model did not return valid structured output after the allowed repairs."""
