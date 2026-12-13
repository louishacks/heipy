"""Adapter for Claude models through the official Anthropic SDK (`heipy[anthropic]`).

Used as the frontier reference in benchmarks. Model id, prices and budget come from
configuration, like every other adapter. Claude Opus 5.5 always thinks (adaptive) and
does not accept sampling parameters, so `temperature` is not sent; depth is set with
`effort` (MODEL_EFFORT, default "medium", the model's own default). Structured output
uses the API's native `output_config.format` (JSON schema), with the prompt-based method
of the base class as fallback.

No refusal fallback model is configured on purpose: a benchmark must measure the model it
names. A refusal is reported as a failed call.
"""

from __future__ import annotations

import json
import time
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from heipy.errors import ModelError
from heipy.models.base import (
    ModelAdapter,
    ModelRequest,
    ModelResponse,
    Pricing,
    StructuredResponse,
    _check,
    _schema_of,
    extract_json,
    was_cut,
)
from heipy.models.budget import Budget
from heipy.trace import Usage

Effort = Literal["low", "medium", "high", "xhigh", "max"]
DEFAULT_MAX_TOKENS = 16000
# Keywords the structured-output API does not accept. They are still validated locally.
_UNSUPPORTED = {
    "discriminator",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minLength",
    "maxLength",
    "pattern",
    "minItems",
    "maxItems",
    "default",
    "title",
}


def anthropic_schema(schema: Any) -> Any:
    """Copy of a JSON Schema the structured-output API accepts: unsupported keywords
    removed and `additionalProperties: false` on every object."""
    if isinstance(schema, list):
        return [anthropic_schema(v) for v in schema]
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in _UNSUPPORTED:
            continue
        if key in ("properties", "$defs"):
            out[key] = {k: anthropic_schema(v) for k, v in value.items()}
        else:
            out[key] = anthropic_schema(value)
    if out.get("type") == "object" or "properties" in out:
        out["additionalProperties"] = False
    return out


class AnthropicAdapter(ModelAdapter):
    def __init__(
        self,
        *,
        model_id: str,
        api_key: str | None = None,
        pricing: Pricing | None = None,
        budget: Budget | None = None,
        effort: Effort = "medium",
        timeout_s: float = 300.0,
        client: Any = None,
    ) -> None:
        self.model_id = model_id
        self.pricing = pricing
        self.budget = budget
        self.effort = effort
        self.structured_mode = "json_schema"
        if client is None:
            try:
                import anthropic
            except ImportError:
                raise ModelError(
                    "MODEL_PROVIDER=anthropic needs the extra: pip install 'heipy[anthropic]'"
                ) from None
            # Without api_key the SDK resolves ANTHROPIC_API_KEY or an `ant auth login` profile.
            client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout_s)
        self._client = client

    async def _create(self, request: ModelRequest, **extra: Any) -> ModelResponse:
        if self.budget is not None:
            self.budget.check()
        system = "\n\n".join(m.content for m in request.messages if m.role == "system")
        messages = [
            {"role": m.role, "content": m.content} for m in request.messages if m.role != "system"
        ]
        output_config: dict[str, Any] = {"effort": self.effort, **extra.pop("output_config", {})}
        kwargs: dict[str, Any] = {
            "model": self.model_id,
            "max_tokens": request.max_tokens or DEFAULT_MAX_TOKENS,
            "messages": messages,
            "output_config": output_config,
            **extra,
        }
        if system:
            kwargs["system"] = system

        start = time.perf_counter()
        try:
            response = await self._client.messages.create(**kwargs)
        except Exception as exc:
            raise _model_error(exc) from exc
        latency = round((time.perf_counter() - start) * 1000, 1)

        usage = self._with_cost(
            Usage(
                input_tokens=getattr(response.usage, "input_tokens", None),
                output_tokens=getattr(response.usage, "output_tokens", None),
            )
        )
        if self.budget is not None:
            self.budget.record(response.model or self.model_id, usage)
        if response.stop_reason == "refusal":
            raise ModelError(f"{self.model_id} declined the request (refusal)")
        text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
        return ModelResponse(
            text=text,
            model=response.model or self.model_id,
            usage=usage,
            latency_ms=latency,
            finish_reason=response.stop_reason,
        )

    async def generate(self, request: ModelRequest) -> ModelResponse:
        return await self._create(request)

    async def generate_structured(
        self, request: ModelRequest, schema: dict[str, Any] | type[BaseModel]
    ) -> StructuredResponse:
        fmt = {"type": "json_schema", "schema": anthropic_schema(_schema_of(schema))}
        try:
            response = await self._create(request, output_config={"format": fmt})
        except ModelError as exc:
            if exc.status_code != 400:
                raise
            # The API rejected this schema: use the prompt-based method instead.
            return await super().generate_structured(request, schema)
        try:
            data = _check(extract_json(response.text, repair=not was_cut(response)), schema)
        except (ValueError, ValidationError) as exc:
            fallback = await super().generate_structured(request, schema)
            return fallback.model_copy(
                update={
                    "attempts": fallback.attempts + 1,
                    "usage": response.usage.add(fallback.usage),
                    "rejected": [
                        f"json_schema reply rejected: {str(exc)[:300]}",
                        *fallback.rejected,
                    ],
                }
            )
        if isinstance(data, BaseModel):
            data = data.model_dump(mode="json")
        return StructuredResponse(data=data, model=response.model, attempts=1, usage=response.usage)


def _model_error(exc: Exception) -> ModelError:
    status = getattr(exc, "status_code", None)
    transient = status is None and any(w in type(exc).__name__ for w in ("Connection", "Timeout"))
    retryable = status in (408, 409, 429, 500, 502, 503, 504, 529) or transient
    message = getattr(exc, "message", None) or str(exc)
    try:
        body = json.dumps(getattr(exc, "body", None))[:300]
    except (TypeError, ValueError):
        body = ""
    return ModelError(
        f"anthropic: {type(exc).__name__} {status or ''}: {message[:300]} {body}".strip(),
        retryable=retryable,
        status_code=status,
    )
