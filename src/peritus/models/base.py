"""Common interface for language model providers.

The runtime never depends on a provider's native function calling. It asks for plain
text or for structured output. When a provider cannot guarantee structured output, the
base class asks for JSON in the prompt, parses it, validates it and allows a limited
number of correction rounds before failing with an explicit error.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any, Literal

from jsonschema import Draft202012Validator
from pydantic import BaseModel, Field, ValidationError

from peritus.errors import StructuredOutputError
from peritus.trace import Usage


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ModelRequest(BaseModel):
    messages: list[Message]
    temperature: float | None = None
    max_tokens: int | None = None


class ModelResponse(BaseModel):
    text: str
    model: str
    usage: Usage = Field(default_factory=Usage)
    latency_ms: float | None = None
    finish_reason: str | None = None


class StructuredResponse(BaseModel):
    data: Any
    model: str
    attempts: int
    usage: Usage = Field(default_factory=Usage)
    rejected: list[str] = Field(default_factory=list)  # why earlier attempts were refused


class Pricing(BaseModel):
    """Prices per million tokens. Always configured, never hardcoded."""

    input_per_million: float
    output_per_million: float
    currency: str = "CHF"

    def cost(self, usage: Usage) -> float | None:
        if usage.input_tokens is None or usage.output_tokens is None:
            return None
        return round(
            usage.input_tokens / 1e6 * self.input_per_million
            + usage.output_tokens / 1e6 * self.output_per_million,
            8,
        )


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> Any:
    """Parse JSON from a model reply, tolerating code fences and surrounding prose."""
    candidates = [m.group(1) for m in _FENCE.finditer(text)] + [text]
    for candidate in candidates:
        candidate = candidate.strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass
        for open_, close in (("{", "}"), ("[", "]")):
            start, end = candidate.find(open_), candidate.rfind(close)
            if 0 <= start < end:
                try:
                    return json.loads(candidate[start : end + 1])
                except json.JSONDecodeError:
                    continue
    raise ValueError("no JSON value found in the reply")


def _schema_of(schema: dict[str, Any] | type[BaseModel]) -> dict[str, Any]:
    return schema.model_json_schema() if isinstance(schema, type) else schema


def _check(data: Any, schema: dict[str, Any] | type[BaseModel]) -> Any:
    if isinstance(schema, type):
        return schema.model_validate(data)
    errors = list(Draft202012Validator(schema).iter_errors(data))
    if errors:
        raise ValueError(
            "; ".join(f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors)
        )
    return data


class ModelAdapter(ABC):
    """Base class for providers. Subclasses implement `generate`."""

    model_id: str
    pricing: Pricing | None = None
    max_repairs: int = 2

    @abstractmethod
    async def generate(self, request: ModelRequest) -> ModelResponse: ...

    def _with_cost(self, usage: Usage) -> Usage:
        if self.pricing is None:
            return usage
        return usage.model_copy(
            update={"estimated_cost": self.pricing.cost(usage), "currency": self.pricing.currency}
        )

    async def generate_structured(
        self, request: ModelRequest, schema: dict[str, Any] | type[BaseModel]
    ) -> StructuredResponse:
        """Prompt-based structured output with validation and bounded repairs.

        Providers with native JSON-schema support override this (Phase 3) but must keep
        the same contract: return validated data, or raise StructuredOutputError.
        """
        schema_json = json.dumps(_schema_of(schema), ensure_ascii=False)
        messages = list(request.messages) + [
            Message(
                role="user",
                content="Reply with one JSON value only, no prose, that validates against "
                f"this JSON Schema:\n{schema_json}",
            )
        ]
        usage = Usage()
        last_error = ""
        rejected: list[str] = []
        model = self.model_id
        for attempt in range(1, self.max_repairs + 2):
            response = await self.generate(request.model_copy(update={"messages": messages}))
            usage, model = usage.add(response.usage), response.model
            try:
                data = _check(extract_json(response.text), schema)
            except (ValueError, ValidationError) as exc:
                last_error = str(exc)[:300]
                rejected.append(last_error)
                messages += [
                    Message(role="assistant", content=response.text),
                    Message(
                        role="user",
                        content=f"That reply is not valid: {last_error}. "
                        "Reply again with corrected JSON only.",
                    ),
                ]
                continue
            if isinstance(data, BaseModel):
                data = data.model_dump(mode="json")
            return StructuredResponse(
                data=data, model=model, attempts=attempt, usage=usage, rejected=rejected
            )
        raise StructuredOutputError(
            f"No valid structured output after {self.max_repairs + 1} attempts: {last_error}"
        )
