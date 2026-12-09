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

from heipy.errors import StructuredOutputError
from heipy.trace import Usage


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


def _branches(schema: Any, root: dict[str, Any]) -> list[dict[str, Any]]:
    """The object variants of a schema: itself, or each branch of a union ($ref resolved)."""
    if not isinstance(schema, dict):
        return []
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        return _branches(root.get("$defs", {}).get(ref.removeprefix("#/$defs/")), root)
    out = [schema] if "properties" in schema else []
    for key in ("oneOf", "anyOf"):
        for branch in schema.get(key, []):
            out += _branches(branch, root)
    return out


def shape_hint(data: Any, schema: dict[str, Any] | type[BaseModel]) -> str:
    """A plain-words note on a reply that has the wrong shape, for the repair message.

    Measured on Apertus 70B: told only "is not valid under any of the given schemas", it
    sent back the same answer-shaped object ({"valid": true}, {"result": 2000}) three
    times. Naming the fields that are not inputs, and the fields of the operation it chose,
    is deterministic and gives it something to correct.
    """
    root = _schema_of(schema)
    if not isinstance(data, dict):
        return ""
    variants = _branches(root, root)
    if not variants:
        return ""
    allowed = {k for v in variants for k in v.get("properties", {})}
    notes = []
    extra = [k for k in data if k not in allowed]
    if extra:
        notes.append(
            f"Remove {', '.join(extra)}: not inputs of this calculation. Never give a result, "
            "an answer or a verdict; a program computes it from the inputs."
        )
    op = data.get("operation")
    for v in variants:
        const = v.get("properties", {}).get("operation", {})
        if op is not None and isinstance(const, dict) and const.get("const") == op:
            fields = [k + ("*" if k in v.get("required", []) else "") for k in v["properties"]]
            notes.append(
                f"Operation {op} takes only these fields (* = required): {', '.join(fields)}. "
                "If the request does not give a required one, choose another operation."
            )
            break
    return " ".join(notes)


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
            parsed: Any = None
            try:
                parsed = extract_json(response.text)
                data = _check(parsed, schema)
            except (ValueError, ValidationError) as exc:
                last_error = str(exc)[:300]
                rejected.append(last_error)
                hint = shape_hint(parsed, schema)
                messages += [
                    Message(role="assistant", content=response.text),
                    Message(
                        role="user",
                        content=f"That reply is not valid: {last_error}. "
                        + (f"{hint} " if hint else "")
                        + "Reply again with corrected JSON only.",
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
