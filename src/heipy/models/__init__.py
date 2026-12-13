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
    "pricing_from_env",
]
