"""Model adapters and configuration from environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping

from peritus.errors import ModelError
from peritus.models.base import (
    Message,
    ModelAdapter,
    ModelRequest,
    ModelResponse,
    Pricing,
    StructuredResponse,
)
from peritus.models.mock import MockAdapter

PHASE_3_PROVIDERS = {"infomaniak", "openai", "openai-compatible", "publicai", "vllm"}


def pricing_from_env(env: Mapping[str, str]) -> Pricing | None:
    inp, out = env.get("MODEL_PRICE_INPUT_PER_MTOK"), env.get("MODEL_PRICE_OUTPUT_PER_MTOK")
    if not inp or not out:
        return None
    return Pricing(
        input_per_million=float(inp),
        output_per_million=float(out),
        currency=env.get("MODEL_PRICE_CURRENCY", "CHF"),
    )


def adapter_from_env(env: Mapping[str, str] | None = None) -> ModelAdapter | None:
    """Build the configured adapter. Returns None when no model is configured.

    MODEL_PROVIDER: "none" (default, deterministic only) or "mock". Real providers
    (Infomaniak and other OpenAI-compatible APIs) are added in Phase 3.
    """
    env = os.environ if env is None else env
    provider = env.get("MODEL_PROVIDER", "none").strip().lower()
    if provider in ("", "none"):
        return None
    if provider == "mock":
        return MockAdapter(model_id=env.get("MODEL_ID") or "mock", pricing=pricing_from_env(env))
    if provider in PHASE_3_PROVIDERS:
        raise ModelError(f"Provider '{provider}' is not implemented yet (planned for Phase 3)")
    raise ModelError(f"Unknown MODEL_PROVIDER '{provider}'")


__all__ = [
    "Message",
    "MockAdapter",
    "ModelAdapter",
    "ModelRequest",
    "ModelResponse",
    "Pricing",
    "StructuredResponse",
    "adapter_from_env",
    "pricing_from_env",
]
