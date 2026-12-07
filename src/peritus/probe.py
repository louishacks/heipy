"""Measure what a model provider actually supports, instead of assuming it.

`peritus probe` lists the provider's models, then makes four tiny requests: plain chat,
native JSON-schema output, prompt-based JSON output and native tool calling. Each costs a
few dozen tokens. The report recommends MODEL_STRUCTURED_OUTPUT for the runtime.
"""

from __future__ import annotations

import json
from typing import Any

from jsonschema import Draft202012Validator

from peritus.models.base import Message, ModelAdapter, ModelRequest
from peritus.models.openai_compat import OpenAICompatAdapter
from peritus.trace import Redactor, Usage

PROBE_SCHEMA = {
    "type": "object",
    "properties": {"canton": {"type": "string"}, "population": {"type": "integer"}},
    "required": ["canton", "population"],
    "additionalProperties": False,
}
PROBE_PROMPT = (
    'Return a JSON object with canton set to "GE" and population set to 500000. '
    "These are test values, not facts."
)
ADD_TOOL = {
    "type": "function",
    "function": {
        "name": "add",
        "description": "Add two integers.",
        "parameters": {
            "type": "object",
            "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
            "required": ["a", "b"],
        },
    },
}


def _req(text: str, max_tokens: int = 60) -> ModelRequest:
    return ModelRequest(
        messages=[Message(role="user", content=text)], temperature=0, max_tokens=max_tokens
    )


async def probe(adapter: ModelAdapter, *, redact: Redactor | None = None) -> dict[str, Any]:
    redact = redact or Redactor()
    report: dict[str, Any] = {"model": adapter.model_id, "checks": {}}
    checks = report["checks"]
    total = Usage()

    async def run(name: str, coro: Any) -> None:
        nonlocal total
        try:
            result, usage = await coro
            checks[name] = result
            if usage is not None:
                total = total.add(usage)
        except Exception as exc:
            checks[name] = {"ok": False, "error": redact(f"{type(exc).__name__}: {exc}")}

    if isinstance(adapter, OpenAICompatAdapter):

        async def models() -> tuple[dict[str, Any], None]:
            ids = await adapter.list_models()
            return {
                "ok": True,
                "count": len(ids),
                "configured_model_listed": adapter.model_id in ids,
                "models": ids,
            }, None

        await run("list_models", models())

    async def chat() -> tuple[dict[str, Any], Usage]:
        r = await adapter.generate(_req("Reply with exactly the word OK.", 5))
        return {
            "ok": "OK" in r.text.upper(),
            "reply": r.text[:50],
            "model": r.model,
            "latency_ms": r.latency_ms,
            "usage": r.usage.model_dump(),
        }, r.usage

    await run("chat", chat())

    if isinstance(adapter, OpenAICompatAdapter):

        async def native_json() -> tuple[dict[str, Any], Usage]:
            fmt = {
                "type": "json_schema",
                "json_schema": {"name": "probe", "schema": PROBE_SCHEMA, "strict": True},
            }
            _, r = await adapter.chat(_req(PROBE_PROMPT), response_format=fmt)
            try:
                data = json.loads(r.text)
                valid = not list(Draft202012Validator(PROBE_SCHEMA).iter_errors(data))
            except json.JSONDecodeError:
                valid = False
            return {
                "ok": valid,
                "accepted": True,
                "raw_reply_is_valid_json": valid,
                "reply": r.text[:200],
                "latency_ms": r.latency_ms,
            }, r.usage

        await run("json_schema", native_json())

        async def tools() -> tuple[dict[str, Any], Usage]:
            message, r = await adapter.chat(
                _req("What is 2 + 3? Use the add tool.", 100), tools=[ADD_TOOL], tool_choice="auto"
            )
            calls = message.get("tool_calls") or []
            first = calls[0].get("function", {}) if calls else {}
            try:
                args = json.loads(first.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = None
            return {
                "ok": first.get("name") == "add" and args == {"a": 2, "b": 3},
                "accepted": True,
                "tool_calls": len(calls),
                "call": first,
                "reply": r.text[:200],
                "latency_ms": r.latency_ms,
            }, r.usage

        await run("tool_calling", tools())

    async def prompt_json() -> tuple[dict[str, Any], Usage]:
        r = await ModelAdapter.generate_structured(adapter, _req(PROBE_PROMPT), PROBE_SCHEMA)
        return {"ok": True, "attempts": r.attempts, "data": r.data}, r.usage

    await run("prompt_json", prompt_json())

    native_ok = checks.get("json_schema", {}).get("ok") is True
    report["usage"] = total.model_dump()
    report["recommendation"] = {
        "MODEL_STRUCTURED_OUTPUT": "json_schema" if native_ok else "prompt",
        "note": "Workflows never depend on native tool calling; it is measured for information.",
    }
    return report
