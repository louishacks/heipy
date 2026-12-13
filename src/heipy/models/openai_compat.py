"""Adapter for OpenAI-compatible chat completion APIs.

Covers Infomaniak AI Services, Public AI, the Hugging Face router, local vLLM and most
frontier APIs. Nothing provider-specific is hardcoded: base URL, model id, key and prices
come from configuration.

Structured output uses the provider's `response_format: json_schema` only when it is
declared as supported (MODEL_STRUCTURED_OUTPUT=json_schema), which `heipy probe`
measures. Otherwise, or if the provider's reply still fails validation, the prompt-based
method of the base class is used. Native tool calling is never used by workflows.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ValidationError

from heipy.config import require_tls
from heipy.errors import ModelError, StructuredOutputError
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

StructuredMode = Literal["prompt", "json_schema"]
_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


def provider_schema(schema: Any) -> Any:
    """Copy of a JSON Schema without OpenAPI-only keywords (Pydantic's `discriminator`),
    which some constrained-decoding backends reject. Validation still uses the original."""
    if isinstance(schema, dict):
        return {k: provider_schema(v) for k, v in schema.items() if k != "discriminator"}
    if isinstance(schema, list):
        return [provider_schema(v) for v in schema]
    return schema


class OpenAICompatAdapter(ModelAdapter):
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_id: str,
        pricing: Pricing | None = None,
        structured_mode: StructuredMode = "prompt",
        budget: Budget | None = None,
        timeout_s: float = 120.0,
        client: httpx.AsyncClient | None = None,
        provider: str = "openai-compatible",
        rate_limit_retries: int = 3,
        seed: int | None = None,
        reasoning_effort: str | None = None,
    ) -> None:
        try:
            require_tls(base_url, "MODEL_BASE_URL")
        except ValueError as exc:
            raise ModelError(str(exc)) from None
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.pricing = pricing
        self.structured_mode = structured_mode
        self.budget = budget
        self.provider = provider
        self._api_key = api_key
        self._client = client or httpx.AsyncClient(timeout=timeout_s)
        self.rate_limit_retries = rate_limit_retries
        # Sent with every request when set (Infomaniak documents both, seed as best effort).
        self.seed = seed
        self.reasoning_effort = reasoning_effort
        self._sleep = asyncio.sleep  # replaced in tests

    @staticmethod
    def _rate_limit_wait(resp: httpx.Response, attempt: int) -> float:
        """Seconds to wait after HTTP 429: Retry-After when given, else 2, 4, 8 s; at most 30."""
        try:
            wait = float(resp.headers.get("retry-after", ""))
        except ValueError:
            wait = 2.0 * 2**attempt
        return min(max(wait, 0.0), 30.0)

    # ----------------------------------------------------------------- HTTP

    async def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"}
        attempt = 0
        while True:
            try:
                resp = await self._client.request(
                    method, f"{self.base_url}{path}", json=body, headers=headers
                )
            except httpx.TimeoutException as exc:
                raise ModelError(f"{self.provider}: request timed out", retryable=True) from exc
            except httpx.HTTPError as exc:
                raise ModelError(f"{self.provider}: network error: {exc}", retryable=True) from exc
            if resp.status_code != 429 or attempt >= self.rate_limit_retries:
                break
            # Rate limit (seen live on Infomaniak, level 1): wait and send again.
            await self._sleep(self._rate_limit_wait(resp, attempt))
            attempt += 1
        if resp.status_code >= 400:
            detail = (
                resp.text[:500].replace(self._api_key, "***") if self._api_key else resp.text[:500]
            )
            limits = {k: v for k, v in resp.headers.items() if k.lower().startswith("x-ratelimit")}
            if resp.status_code == 429 and limits:
                detail += f" (after {attempt} retries; limits: {limits})"
            raise ModelError(
                f"{self.provider}: HTTP {resp.status_code}: {detail}",
                retryable=resp.status_code in _RETRYABLE_STATUS,
                status_code=resp.status_code,
            )
        try:
            data: dict[str, Any] = resp.json()
            return data
        except json.JSONDecodeError as exc:
            raise ModelError(f"{self.provider}: response is not JSON") from exc

    async def list_models(self) -> list[str]:
        data = await self._request("GET", "/models")
        return sorted(m.get("id", "") for m in data.get("data", []) if isinstance(m, dict))

    async def chat(
        self, request: ModelRequest, **extra: Any
    ) -> tuple[dict[str, Any], ModelResponse]:
        if self.budget is not None:
            self.budget.check()
        body: dict[str, Any] = {
            "model": self.model_id,
            "messages": [m.model_dump() for m in request.messages],
            **extra,
        }
        if request.temperature is not None:
            body["temperature"] = request.temperature
        if request.max_tokens is not None:
            body["max_tokens"] = request.max_tokens
        if self.seed is not None:
            body["seed"] = self.seed
        if self.reasoning_effort is not None:
            body["reasoning_effort"] = self.reasoning_effort

        start = time.perf_counter()
        data = await self._request("POST", "/chat/completions", body)
        latency = round((time.perf_counter() - start) * 1000, 1)

        raw_usage = data.get("usage") or {}
        usage = self._with_cost(
            Usage(
                input_tokens=raw_usage.get("prompt_tokens"),
                output_tokens=raw_usage.get("completion_tokens"),
            )
        )
        if self.budget is not None:
            self.budget.record(data.get("model") or self.model_id, usage)
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError(f"{self.provider}: unexpected response shape") from exc
        return message, ModelResponse(
            text=message.get("content") or "",
            model=data.get("model") or self.model_id,
            usage=usage,
            latency_ms=latency,
            finish_reason=choice.get("finish_reason"),
        )

    # ----------------------------------------------------------------- interface

    async def generate(self, request: ModelRequest) -> ModelResponse:
        _, response = await self.chat(request)
        return response

    async def generate_structured(
        self, request: ModelRequest, schema: dict[str, Any] | type[BaseModel]
    ) -> StructuredResponse:
        if self.structured_mode != "json_schema":
            return await super().generate_structured(request, schema)
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": "result",
                "schema": provider_schema(_schema_of(schema)),
                "strict": True,
            },
        }
        try:
            _, response = await self.chat(request, response_format=response_format)
        except ModelError as exc:
            if exc.status_code not in (400, 422):
                raise
            # The provider rejected this schema: use the prompt-based method instead.
            return await super().generate_structured(request, schema)
        try:
            data = _check(extract_json(response.text, repair=not was_cut(response)), schema)
        except (ValueError, ValidationError) as exc:
            native_error = (
                f"json_schema reply rejected: {str(exc)[:300]} "
                f"(finish_reason={response.finish_reason}, reply_chars={len(response.text)}, "
                f"output_tokens={response.usage.output_tokens})"
            )
            # The provider accepted the schema but did not honour it: fall back to the
            # prompt-based method, counting this attempt's usage.
            try:
                fallback = await super().generate_structured(request, schema)
            except StructuredOutputError:
                raise
            return fallback.model_copy(
                update={
                    "attempts": fallback.attempts + 1,
                    "usage": response.usage.add(fallback.usage),
                    "rejected": [native_error, *fallback.rejected],
                }
            )
        if isinstance(data, BaseModel):
            data = data.model_dump(mode="json")
        return StructuredResponse(data=data, model=response.model, attempts=1, usage=response.usage)

    async def aclose(self) -> None:
        await self._client.aclose()
