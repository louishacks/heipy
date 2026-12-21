"""Model adapters and configuration from environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from heipy.errors import ModelError
from heipy.models.base import (
    Message,
    ModelAdapter,
    ModelRequest,
    ModelResponse,
    Pricing,
    StructuredResponse,
)
from heipy.models.budget import Budget, BudgetExceededError
from heipy.models.mock import MockAdapter
from heipy.models.openai_compat import OpenAICompatAdapter

OPENAI_COMPATIBLE = {"infomaniak", "openai-compatible"}


def pricing_from_env(env: Mapping[str, str]) -> Pricing | None:
    inp, out = env.get("MODEL_PRICE_INPUT_PER_MTOK"), env.get("MODEL_PRICE_OUTPUT_PER_MTOK")
    if not inp or not out:
        return None
    return Pricing(
        input_per_million=float(inp),
        output_per_million=float(out),
        currency=env.get("MODEL_PRICE_CURRENCY", "CHF"),
    )


def budget_from_env(env: Mapping[str, str], pricing: Pricing | None) -> Budget | None:
    total, daily = env.get("MODEL_BUDGET"), env.get("MODEL_BUDGET_DAILY")
    if not total and not daily:
        return None
    if pricing is None:
        raise ModelError(
            "MODEL_BUDGET and MODEL_BUDGET_DAILY need MODEL_PRICE_INPUT_PER_MTOK and "
            "MODEL_PRICE_OUTPUT_PER_MTOK"
        )
    ledger = Path(env.get("MODEL_USAGE_LEDGER") or ".heipy/usage.jsonl")
    return Budget(
        float(total) if total else None,
        pricing.currency,
        ledger,
        daily_limit=float(daily) if daily else None,
    )


def adapter_from_env(env: Mapping[str, str] | None = None) -> ModelAdapter | None:
    """Build the configured adapter. Returns None when no model is configured.

    MODEL_PROVIDER: "none" (default, deterministic only), "mock", "infomaniak",
    "openai-compatible" or "anthropic". Infomaniak and openai-compatible need
    MODEL_BASE_URL, MODEL_API_KEY and MODEL_ID, and send MODEL_SEED and
    MODEL_REASONING_EFFORT with every request when they are set; anthropic needs MODEL_ID and a key
    (ANTHROPIC_API_KEY or an `ant auth login` profile), and reads MODEL_EFFORT.
    """
    env = os.environ if env is None else env
    provider = env.get("MODEL_PROVIDER", "none").strip().lower()
    if provider in ("", "none"):
        return None
    pricing = pricing_from_env(env)
    if provider == "mock":
        return MockAdapter(model_id=env.get("MODEL_ID") or "mock", pricing=pricing)
    if provider in OPENAI_COMPATIBLE:
        missing = [k for k in ("MODEL_BASE_URL", "MODEL_API_KEY", "MODEL_ID") if not env.get(k)]
        if missing:
            raise ModelError(f"MODEL_PROVIDER={provider} needs {', '.join(missing)}")
        mode = env.get("MODEL_STRUCTURED_OUTPUT", "prompt").strip().lower()
        if mode not in ("prompt", "json_schema"):
            raise ModelError("MODEL_STRUCTURED_OUTPUT must be 'prompt' or 'json_schema'")
        seed_text = env.get("MODEL_SEED", "").strip()
        if seed_text and not seed_text.lstrip("-").isdigit():
            raise ModelError("MODEL_SEED must be a whole number")
        reasoning = env.get("MODEL_REASONING_EFFORT", "").strip().lower() or None
        if reasoning not in (None, "none", "low", "medium", "high"):
            raise ModelError("MODEL_REASONING_EFFORT must be none, low, medium or high")
        return OpenAICompatAdapter(
            base_url=env["MODEL_BASE_URL"],
            api_key=env["MODEL_API_KEY"],
            model_id=env["MODEL_ID"],
            pricing=pricing,
            structured_mode=mode,  # type: ignore[arg-type]
            budget=budget_from_env(env, pricing),
            timeout_s=float(env.get("MODEL_TIMEOUT_S") or 120),
            provider=provider,
            seed=int(seed_text) if seed_text else None,
            reasoning_effort=reasoning,
        )
    if provider == "anthropic":
        if not env.get("MODEL_ID"):
            raise ModelError("MODEL_PROVIDER=anthropic needs MODEL_ID (e.g. claude-opus-5-5)")
        effort = env.get("MODEL_EFFORT", "medium").strip().lower()
        if effort not in ("low", "medium", "high", "xhigh", "max"):
            raise ModelError("MODEL_EFFORT must be low, medium, high, xhigh or max")
        from heipy.models.anthropic import AnthropicAdapter

        return AnthropicAdapter(
            model_id=env["MODEL_ID"],
            api_key=env.get("ANTHROPIC_API_KEY") or None,
            pricing=pricing,
            budget=budget_from_env(env, pricing),
            effort=effort,  # type: ignore[arg-type]
            timeout_s=float(env.get("MODEL_TIMEOUT_S") or 300),
        )
    raise ModelError(f"Unknown MODEL_PROVIDER '{provider}'")


def choices_from_env(env: Mapping[str, str] | None = None) -> dict[str, ModelAdapter]:
    """Models a person may pick per request, by id, the default (MODEL_ID) first.

    MODEL_CHOICES is a comma-separated list of model ids served by the same provider, key
    and base URL. An entry may carry its own prices per million tokens:
    `id|input|output`. Without them it uses MODEL_PRICE_*; when a budget is set
    (MODEL_BUDGET or MODEL_BUDGET_DAILY), every entry other than MODEL_ID must carry its
    prices, so spending is never counted at another model's rate. Empty when MODEL_CHOICES
    is unset or no model is configured.
    """
    env = os.environ if env is None else env
    default = adapter_from_env(env)
    text = env.get("MODEL_CHOICES", "").strip()
    if default is None or not text:
        return {}
    budgeted = bool(env.get("MODEL_BUDGET") or env.get("MODEL_BUDGET_DAILY"))
    choices: dict[str, ModelAdapter] = {default.model_id: default}
    for entry in filter(None, (e.strip() for e in text.split(","))):
        model_id, *prices = (p.strip() for p in entry.split("|"))
        if not model_id or len(prices) not in (0, 2):
            raise ModelError(f"MODEL_CHOICES entry '{entry}' must be 'id' or 'id|input|output'")
        if model_id in choices:
            continue
        sub = dict(env, MODEL_ID=model_id)
        if prices:
            try:
                [float(p) for p in prices]
            except ValueError:
                raise ModelError(f"MODEL_CHOICES prices for '{model_id}' must be numbers") from None
            sub["MODEL_PRICE_INPUT_PER_MTOK"], sub["MODEL_PRICE_OUTPUT_PER_MTOK"] = prices
        elif budgeted:
            raise ModelError(
                f"MODEL_CHOICES entry '{model_id}' needs its prices ('id|input|output') "
                "when a budget is set"
            )
        adapter = adapter_from_env(sub)
        assert adapter is not None
        choices[model_id] = adapter
    return choices


__all__ = [
    "Budget",
    "BudgetExceededError",
    "Message",
    "MockAdapter",
    "ModelAdapter",
    "ModelRequest",
    "ModelResponse",
    "OpenAICompatAdapter",
    "Pricing",
    "StructuredResponse",
    "adapter_from_env",
    "budget_from_env",
    "choices_from_env",
    "pricing_from_env",
]
