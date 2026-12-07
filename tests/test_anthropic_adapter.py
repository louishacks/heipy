"""AnthropicAdapter against a fake SDK client (no network)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from peritus.errors import ModelError
from peritus.models import Message, ModelRequest, Pricing, adapter_from_env
from peritus.models.anthropic import AnthropicAdapter, anthropic_schema
from peritus.models.budget import Budget, BudgetExceededError


class FakeMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        text, stop = reply if isinstance(reply, tuple) else (reply, "end_turn")
        return SimpleNamespace(
            model="claude-opus-5-5",
            stop_reason=stop,
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text=text),
            ],
            usage=SimpleNamespace(input_tokens=1000, output_tokens=500),
        )


def adapter(replies, **kwargs):
    fake = FakeMessages(replies)
    return AnthropicAdapter(
        model_id="claude-opus-5-5",
        pricing=Pricing(input_per_million=4, output_per_million=20),
        client=SimpleNamespace(messages=fake),
        **kwargs,
    ), fake


REQUEST = ModelRequest(
    messages=[Message(role="system", content="Be exact."), Message(role="user", content="2+2?")],
    temperature=0,
    max_tokens=200,
)


async def test_generate_maps_system_effort_and_cost() -> None:
    a, fake = adapter(["4"])
    response = await a.generate(REQUEST)
    assert response.text == "4"  # thinking blocks are not part of the text
    call = fake.calls[0]
    assert call["system"] == "Be exact."
    assert call["messages"] == [{"role": "user", "content": "2+2?"}]
    assert call["output_config"] == {"effort": "medium"}
    assert "temperature" not in call  # rejected by Claude Opus 5.5
    assert response.usage.estimated_cost == pytest.approx(1000 * 4e-6 + 500 * 20e-6)


async def test_structured_output_uses_native_json_schema() -> None:
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "number", "minimum": 0}},
        "required": ["answer"],
    }
    a, fake = adapter([json.dumps({"answer": 4})])
    result = await a.generate_structured(REQUEST, schema)
    assert result.data == {"answer": 4} and result.attempts == 1
    fmt = fake.calls[0]["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["schema"]["additionalProperties"] is False
    assert "minimum" not in fmt["schema"]["properties"]["answer"]


async def test_invalid_structured_reply_falls_back_to_prompt_method() -> None:
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "number"}},
        "required": ["answer"],
    }
    a, _ = adapter(["not json", '{"answer": 4}'])
    result = await a.generate_structured(REQUEST, schema)
    assert result.data == {"answer": 4} and result.attempts == 2


async def test_refusal_is_an_error_and_budget_is_enforced(tmp_path) -> None:
    budget = Budget(0.006, "CHF", tmp_path / "ledger.jsonl")
    a, _ = adapter([("", "refusal"), "ok"], budget=budget)
    with pytest.raises(ModelError, match="refusal"):
        await a.generate(REQUEST)
    # The refused call was billed (0.014 > 0.006): the next call is refused locally.
    with pytest.raises(BudgetExceededError):
        await a.generate(REQUEST)


async def test_api_errors_carry_status() -> None:
    class RateLimitError(Exception):
        status_code = 429
        message = "slow down"

    a, _ = adapter([RateLimitError()])
    with pytest.raises(ModelError) as exc:
        await a.generate(REQUEST)
    assert exc.value.status_code == 429 and exc.value.retryable


def test_schema_conversion_keeps_structure() -> None:
    schema = {
        "$defs": {"A": {"type": "object", "properties": {"x": {"type": "string", "maxLength": 3}}}},
        "oneOf": [{"$ref": "#/$defs/A"}],
        "discriminator": {"propertyName": "x"},
    }
    out = anthropic_schema(schema)
    assert "discriminator" not in out
    assert out["$defs"]["A"]["additionalProperties"] is False
    assert out["$defs"]["A"]["properties"]["x"] == {"type": "string"}


def test_from_env() -> None:
    env = {
        "MODEL_PROVIDER": "anthropic",
        "MODEL_ID": "claude-opus-5-5",
        "ANTHROPIC_API_KEY": "k",
        "MODEL_EFFORT": "low",
    }
    a = adapter_from_env(env)
    assert isinstance(a, AnthropicAdapter) and a.effort == "low"
    with pytest.raises(ModelError, match="MODEL_ID"):
        adapter_from_env({"MODEL_PROVIDER": "anthropic"})
    with pytest.raises(ModelError, match="MODEL_EFFORT"):
        adapter_from_env({**env, "MODEL_EFFORT": "extreme"})
