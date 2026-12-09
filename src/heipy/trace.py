"""Execution traces.

A trace records observable operations only: steps, tools, sources, durations, token usage
and errors. It never asks for or stores the model's private reasoning. Secrets are
redacted before anything is stored.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, Field

REDACTED = "***"
_SECRET_KEY = re.compile(r"(api[_-]?key|token|secret|password|passwd|authorization|cookie)", re.I)
_PREVIEW_LIMIT = 2000

StepType = Literal["tool", "llm", "validate", "input"]
StepStatus = Literal["success", "failed", "skipped"]


_N = TypeVar("_N", int, float)


class Usage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost: float | None = None
    currency: str | None = None

    def add(self, other: Usage) -> Usage:
        def _sum(a: _N | None, b: _N | None) -> _N | None:
            return b if a is None else a if b is None else a + b

        return Usage(
            input_tokens=_sum(self.input_tokens, other.input_tokens),
            output_tokens=_sum(self.output_tokens, other.output_tokens),
            estimated_cost=_sum(self.estimated_cost, other.estimated_cost),
            currency=self.currency or other.currency,
        )


class StepTrace(BaseModel):
    id: str
    type: StepType
    status: StepStatus = "success"
    tool: str | None = None
    model: str | None = None
    attempts: int = 0
    duration_ms: float = 0.0
    error: str | None = None
    usage: Usage | None = None
    output_preview: Any = None
    # Generated texts a check rejected, with the figures it could not find (llm steps).
    rejected: list[dict[str, Any]] = Field(default_factory=list)


class RunTrace(BaseModel):
    run_id: str
    skill: str
    status: Literal[
        "running", "success", "partial", "failed", "no_match", "needs_clarification"
    ] = "running"
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    duration_ms: float = 0.0
    inputs: Any = None
    steps: list[StepTrace] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    error: str | None = None


class Redactor:
    """Removes secrets from anything that goes into a trace.

    Values under secret-looking keys are replaced, and any known secret string
    (for example the configured API key) is masked wherever it appears.
    """

    def __init__(self, secrets: list[str] | None = None) -> None:
        self._secrets = [s for s in (secrets or []) if s and len(s) >= 4]

    def __call__(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {
                k: (REDACTED if isinstance(k, str) and _SECRET_KEY.search(k) else self(v))
                for k, v in value.items()
            }
        if isinstance(value, list | tuple):
            return [self(v) for v in value]
        if isinstance(value, str):
            for secret in self._secrets:
                value = value.replace(secret, REDACTED)
            return value
        return value


def preview(value: Any, limit: int = _PREVIEW_LIMIT) -> Any:
    """Keep small JSON-like values as they are; truncate large ones to a string."""
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    text = repr(value)
    if len(text) <= limit:
        return value
    return text[:limit] + f"... [truncated, {len(text)} chars]"


class Stopwatch:
    def __init__(self) -> None:
        self._start = time.perf_counter()

    @property
    def ms(self) -> float:
        return round((time.perf_counter() - self._start) * 1000, 3)
