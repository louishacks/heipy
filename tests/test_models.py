from __future__ import annotations

import pytest
from pydantic import BaseModel

from heipy.errors import ModelError, StructuredOutputError
from heipy.models import MockAdapter, Pricing, adapter_from_env, choices_from_env
from heipy.models.base import Message, ModelRequest, ModelResponse, extract_json, was_cut
from heipy.trace import Usage

REQ = ModelRequest(messages=[Message(role="user", content="one two three")])


class Answer(BaseModel):
    canton: str
    growth: float


async def test_mock_replies_in_order_and_counts_tokens() -> None:
    m = MockAdapter(["first reply", "second"])
    r1, r2 = await m.generate(REQ), await m.generate(REQ)
    assert (r1.text, r2.text) == ("first reply", "second")
    assert r1.usage.input_tokens == 3 and r1.usage.output_tokens == 2
    with pytest.raises(ModelError, match="ran out"):
        await m.generate(REQ)


async def test_mock_cost_estimate() -> None:
    m = MockAdapter(["a b"], pricing=Pricing(input_per_million=1_000_000, output_per_million=0))
    r = await m.generate(REQ)
    assert r.usage.estimated_cost == 3.0 and r.usage.currency == "CHF"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1}', {"a": 1}),
        ('Sure!\n```json\n{"a": 1}\n```\nDone.', {"a": 1}),
        ('Result: {"a": [1, 2]} as asked', {"a": [1, 2]}),
        ("[1, 2]", [1, 2]),
    ],
)
def test_extract_json(text: str, expected: object) -> None:
    assert extract_json(text) == expected


def test_extract_json_fails_cleanly() -> None:
    with pytest.raises(ValueError):
        extract_json("no json here")


async def test_structured_output_first_try() -> None:
    m = MockAdapter(['{"canton": "GE", "growth": 0.12}'])
    out = await m.generate_structured(REQ, Answer)
    assert out.data == {"canton": "GE", "growth": 0.12}
    assert out.attempts == 1


async def test_structured_output_repairs_then_succeeds() -> None:
    m = MockAdapter(["I think about 12%", '{"canton": "GE"}', '{"canton": "GE", "growth": 0.12}'])
    out = await m.generate_structured(REQ, Answer)
    assert out.attempts == 3
    assert out.usage.output_tokens == 4 + 2 + 4
    # The correction prompt tells the model what was wrong.
    assert "not valid" in m.requests[1].messages[-1].content


async def test_structured_output_with_json_schema_dict() -> None:
    schema = {"type": "object", "required": ["n"], "properties": {"n": {"type": "integer"}}}
    m = MockAdapter(['{"n": "x"}', '{"n": 4}'])
    out = await m.generate_structured(REQ, schema)
    assert out.data == {"n": 4} and out.attempts == 2


async def test_structured_output_gives_up_explicitly() -> None:
    m = MockAdapter(["nope", "still nope", "never"])
    with pytest.raises(StructuredOutputError, match="after 3 attempts"):
        await m.generate_structured(REQ, Answer)


def test_adapter_from_env() -> None:
    assert adapter_from_env({}) is None
    assert adapter_from_env({"MODEL_PROVIDER": "none"}) is None
    mock = adapter_from_env(
        {
            "MODEL_PROVIDER": "mock",
            "MODEL_PRICE_INPUT_PER_MTOK": "0.7",
            "MODEL_PRICE_OUTPUT_PER_MTOK": "2.5",
        }
    )
    assert isinstance(mock, MockAdapter) and mock.pricing is not None
    with pytest.raises(ModelError, match="needs MODEL_BASE_URL"):
        adapter_from_env({"MODEL_PROVIDER": "infomaniak"})
    with pytest.raises(ModelError, match="Unknown"):
        adapter_from_env({"MODEL_PROVIDER": "magic"})


def test_choices_from_env() -> None:
    base = {
        "MODEL_PROVIDER": "infomaniak",
        "MODEL_BASE_URL": "https://api.example.ch/v1",
        "MODEL_API_KEY": "k",
        "MODEL_ID": "swiss-ai/Apertus",
        "MODEL_PRICE_INPUT_PER_MTOK": "0.7",
        "MODEL_PRICE_OUTPUT_PER_MTOK": "2.5",
    }
    assert choices_from_env(base) == {}
    assert choices_from_env({"MODEL_CHOICES": "a,b"}) == {}  # no model configured
    choices = choices_from_env({**base, "MODEL_CHOICES": " org/qwen|0.5|1.5 , swiss-ai/Apertus, x"})
    assert list(choices) == ["swiss-ai/Apertus", "org/qwen", "x"]
    qwen = choices["org/qwen"]
    assert qwen.model_id == "org/qwen" and qwen.pricing is not None
    assert (qwen.pricing.input_per_million, qwen.pricing.output_per_million) == (0.5, 1.5)
    assert choices["x"].pricing == choices["swiss-ai/Apertus"].pricing
    with pytest.raises(ModelError, match="needs its prices"):
        choices_from_env({**base, "MODEL_BUDGET": "10", "MODEL_CHOICES": "org/qwen"})
    budgeted = choices_from_env({**base, "MODEL_BUDGET": "10", "MODEL_CHOICES": "q|1|2"})
    assert list(budgeted) == ["swiss-ai/Apertus", "q"]
    with pytest.raises(ModelError, match="must be 'id' or"):
        choices_from_env({**base, "MODEL_CHOICES": "q|1"})
    with pytest.raises(ModelError, match="must be numbers"):
        choices_from_env({**base, "MODEL_CHOICES": "q|a|b"})


def test_usage_add() -> None:
    total = Usage(input_tokens=1).add(Usage(input_tokens=2, output_tokens=5))
    assert (total.input_tokens, total.output_tokens) == (3, 5)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1,}', {"a": 1}),
        ("{'canton': 'VD', 'growth': 1.50}", {"canton": "VD", "growth": 1.5}),
        ('Here:\n```json\n{"a": "x",}\n```', {"a": "x"}),
        ('{"a": 1 "b": -2.5e3}', {"a": 1, "b": -2500.0}),
    ],
)
def test_extract_json_repairs_syntax_only_when_asked(text: str, expected: object) -> None:
    with pytest.raises(ValueError):
        extract_json(text)
    assert extract_json(text, repair=True) == expected


@pytest.mark.parametrize(
    "text",
    [
        "no json here",
        "{'total': 1'250.50}",  # the repair would read 1: a changed number is never accepted
        "{,}",  # nothing left to keep
    ],
)
def test_extract_json_refuses_repairs_that_change_content(text: str) -> None:
    with pytest.raises(ValueError):
        extract_json(text, repair=True)


async def test_structured_output_repairs_locally_instead_of_a_paid_round() -> None:
    m = MockAdapter(["{'canton': 'VD', 'growth': 0.8,}"])
    r = await m.generate_structured(REQ, Answer)
    assert r.data == {"canton": "VD", "growth": 0.8} and r.attempts == 1


async def test_a_reply_cut_by_the_token_limit_is_not_completed() -> None:
    assert was_cut(ModelResponse(text="{", model="m", finish_reason="length"))

    class Cut(MockAdapter):
        async def generate(self, request: ModelRequest) -> ModelResponse:
            reply = await super().generate(request)
            if reply.text.endswith("0."):
                return reply.model_copy(update={"finish_reason": "length"})
            return reply

    m = Cut(['{"canton": "VD", "growth": 0.', '{"canton": "VD", "growth": 0.8}'])
    r = await m.generate_structured(REQ, Answer)
    assert r.attempts == 2 and r.data["growth"] == 0.8
