"""OpenAI-compatible adapter, budget, probe and .env loading, against a fake HTTP server."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from heipy.config import load_env, read_dotenv
from heipy.errors import ModelError, StructuredOutputError
from heipy.models import (
    Budget,
    BudgetExceededError,
    OpenAICompatAdapter,
    Pricing,
    adapter_from_env,
)
from heipy.models.base import Message, ModelRequest
from heipy.probe import probe

BASE = "https://api.example.test/2/ai/123/openai/v1"
KEY = "secret-token-123"
REQ = ModelRequest(messages=[Message(role="user", content="hi")], temperature=0)


def completion(content: str | None, *, tool_calls: list | None = None, usage=(10, 5)) -> dict:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {
        "model": "swiss-ai/Apertus-v1.5-70B",
        "choices": [{"message": message, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]},
    }


class FakeServer:
    def __init__(self, replies: list[httpx.Response | Exception]) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def body(self, i: int) -> dict:
        return json.loads(self.requests[i].content)


def adapter(server: FakeServer, **kw: Any) -> OpenAICompatAdapter:
    return OpenAICompatAdapter(
        base_url=BASE,
        api_key=KEY,
        model_id="swiss-ai/Apertus-v1.5-70B",
        client=httpx.AsyncClient(transport=httpx.MockTransport(server)),
        **kw,
    )


def ok(data: dict) -> httpx.Response:
    return httpx.Response(200, json=data)


async def test_generate_sends_openai_request_and_reads_usage() -> None:
    server = FakeServer([ok(completion("Hello"))])
    a = adapter(server, pricing=Pricing(input_per_million=0.7, output_per_million=2.5))
    r = await a.generate(REQ)
    req = server.requests[0]
    assert str(req.url) == f"{BASE}/chat/completions"
    assert req.headers["Authorization"] == f"Bearer {KEY}"
    assert server.body(0) == {
        "model": "swiss-ai/Apertus-v1.5-70B",
        "messages": [{"role": "user", "content": "hi"}],
        "temperature": 0,
    }
    assert r.text == "Hello" and r.usage.input_tokens == 10 and r.usage.output_tokens == 5
    assert r.usage.estimated_cost == pytest.approx(10 / 1e6 * 0.7 + 5 / 1e6 * 2.5)
    assert r.latency_ms is not None


@pytest.mark.parametrize(
    ("status", "retryable"), [(429, True), (503, True), (401, False), (422, False)]
)
async def test_http_errors(status: int, retryable: bool) -> None:
    server = FakeServer([httpx.Response(status, text=f"bad key {KEY}")])
    with pytest.raises(ModelError) as exc:
        await adapter(server, rate_limit_retries=0).generate(REQ)
    assert exc.value.retryable is retryable
    assert KEY not in str(exc.value)  # the key is never echoed back


async def test_network_errors_are_retryable() -> None:
    server = FakeServer([httpx.ConnectError("down")])
    with pytest.raises(ModelError) as exc:
        await adapter(server).generate(REQ)
    assert exc.value.retryable


async def test_bad_response_shape() -> None:
    with pytest.raises(ModelError, match="unexpected response shape"):
        await adapter(FakeServer([ok({"choices": []})])).generate(REQ)


def test_https_required() -> None:
    with pytest.raises(ModelError, match="https"):
        OpenAICompatAdapter(base_url="http://evil.test/v1", api_key="k", model_id="m")


async def test_list_models() -> None:
    server = FakeServer([ok({"data": [{"id": "b"}, {"id": "a"}]})])
    assert await adapter(server).list_models() == ["a", "b"]
    assert str(server.requests[0].url) == f"{BASE}/models"


async def test_structured_prompt_mode_does_not_send_response_format() -> None:
    server = FakeServer([ok(completion('{"n": 1}'))])
    out = await adapter(server).generate_structured(REQ, {"type": "object"})
    assert out.data == {"n": 1}
    assert "response_format" not in server.body(0)


async def test_structured_json_schema_mode() -> None:
    schema = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
    server = FakeServer([ok(completion('{"n": 2}'))])
    out = await adapter(server, structured_mode="json_schema").generate_structured(REQ, schema)
    assert out.data == {"n": 2} and out.attempts == 1
    assert server.body(0)["response_format"]["json_schema"]["schema"] == schema


async def test_json_schema_mode_falls_back_when_not_honoured() -> None:
    schema = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
    server = FakeServer([ok(completion("n is 2")), ok(completion('{"n": 2}'))])
    out = await adapter(server, structured_mode="json_schema").generate_structured(REQ, schema)
    assert out.data == {"n": 2} and out.attempts == 2
    assert out.usage.input_tokens == 20
    assert "response_format" not in server.body(1)


async def test_json_schema_mode_gives_up_explicitly() -> None:
    server = FakeServer([ok(completion("no"))] * 4)
    a = adapter(server, structured_mode="json_schema")
    with pytest.raises(StructuredOutputError):
        await a.generate_structured(REQ, {"type": "object"})


async def test_budget_records_and_stops(tmp_path: Path) -> None:
    ledger = tmp_path / "usage.jsonl"
    pricing = Pricing(input_per_million=1_000_000, output_per_million=0)  # 1 CHF per token
    server = FakeServer([ok(completion("a", usage=(2, 1))), ok(completion("b", usage=(2, 1)))])
    a = adapter(server, pricing=pricing, budget=Budget(3.0, "CHF", ledger))
    await a.generate(REQ)  # 2 CHF
    await a.generate(REQ)  # 4 CHF: allowed because 2 < 3 before the call
    with pytest.raises(BudgetExceededError, match="4.0000 of 3.00 CHF"):
        await a.generate(REQ)
    lines = [json.loads(x) for x in ledger.read_text().splitlines()]
    assert [x["cost"] for x in lines] == [2.0, 2.0]
    assert len(server.requests) == 2  # no third request was sent


def test_adapter_from_env(tmp_path: Path) -> None:
    env = {
        "MODEL_PROVIDER": "infomaniak",
        "MODEL_BASE_URL": BASE,
        "MODEL_API_KEY": KEY,
        "MODEL_ID": "swiss-ai/Apertus-v1.5-70B",
        "MODEL_PRICE_INPUT_PER_MTOK": "0.7",
        "MODEL_PRICE_OUTPUT_PER_MTOK": "2.5",
        "MODEL_BUDGET": "5",
        "MODEL_USAGE_LEDGER": str(tmp_path / "l.jsonl"),
        "MODEL_STRUCTURED_OUTPUT": "json_schema",
    }
    a = adapter_from_env(env)
    assert isinstance(a, OpenAICompatAdapter)
    assert a.structured_mode == "json_schema" and a.budget and a.budget.limit == 5
    with pytest.raises(ModelError, match="needs MODEL_API_KEY"):
        adapter_from_env({**env, "MODEL_API_KEY": ""})
    with pytest.raises(ModelError, match="MODEL_BUDGET and MODEL_BUDGET_DAILY need"):
        adapter_from_env({**env, "MODEL_PRICE_INPUT_PER_MTOK": ""})
    with pytest.raises(ModelError, match="MODEL_STRUCTURED_OUTPUT"):
        adapter_from_env({**env, "MODEL_STRUCTURED_OUTPUT": "magic"})


async def test_seed_and_reasoning_effort_are_sent_when_set() -> None:
    server = FakeServer([ok(completion("a")), ok(completion("b"))])
    await adapter(server, seed=42, reasoning_effort="none").generate(REQ)
    assert server.body(0)["seed"] == 42 and server.body(0)["reasoning_effort"] == "none"
    await adapter(server).generate(REQ)
    assert "seed" not in server.body(1) and "reasoning_effort" not in server.body(1)


def test_seed_and_reasoning_effort_from_env() -> None:
    env = {"MODEL_PROVIDER": "infomaniak", "MODEL_BASE_URL": BASE, "MODEL_API_KEY": KEY,
           "MODEL_ID": "m", "MODEL_SEED": "1291", "MODEL_REASONING_EFFORT": "None"}  # fmt: skip
    a = adapter_from_env(env)
    assert isinstance(a, OpenAICompatAdapter)
    assert (a.seed, a.reasoning_effort) == (1291, "none")
    with pytest.raises(ModelError, match="MODEL_SEED"):
        adapter_from_env({**env, "MODEL_SEED": "abc"})
    with pytest.raises(ModelError, match="MODEL_REASONING_EFFORT"):
        adapter_from_env({**env, "MODEL_REASONING_EFFORT": "max"})


def test_dotenv(tmp_path: Path) -> None:
    f = tmp_path / ".env"
    f.write_text("# comment\nexport A=1\nB=\"two words\"\nC='x=y'\n\nnot a line\nD=$(rm -rf /)\n")
    assert read_dotenv(f) == {"A": "1", "B": "two words", "C": "x=y", "D": "$(rm -rf /)"}
    env = load_env(f, base={"A": "from-shell"})
    assert env["A"] == "from-shell" and env["B"] == "two words"  # real env wins
    assert load_env(tmp_path / "missing", base={}) == {}


async def test_probe_reports_capabilities() -> None:
    tool_call = [
        {
            "id": "1",
            "type": "function",
            "function": {"name": "add", "arguments": '{"a": 2, "b": 3}'},
        }
    ]
    server = FakeServer(
        [
            ok({"data": [{"id": "swiss-ai/Apertus-v1.5-70B"}]}),
            ok(completion("OK")),
            ok(completion('{"canton": "GE", "population": 500000}')),
            ok(completion(None, tool_calls=tool_call)),
            ok(completion('{"canton": "GE", "population": 500000}')),
        ]
    )
    report = await probe(adapter(server))
    c = report["checks"]
    assert c["list_models"]["configured_model_listed"] is True
    assert c["chat"]["ok"] and c["json_schema"]["ok"] and c["tool_calling"]["ok"]
    assert c["prompt_json"]["ok"] and c["prompt_json"]["attempts"] == 1
    assert report["recommendation"]["MODEL_STRUCTURED_OUTPUT"] == "json_schema"
    assert report["usage"]["input_tokens"] == 40
    assert server.body(2)["response_format"]["type"] == "json_schema"
    assert server.body(3)["tools"][0]["function"]["name"] == "add"


async def test_probe_records_failures_without_crashing() -> None:
    server = FakeServer(
        [
            ok({"data": []}),
            ok(completion("OK")),
            httpx.Response(400, text="response_format not supported"),
            httpx.Response(400, text="tools not supported"),
            ok(completion('sure: {"canton": "GE", "population": 500000}')),
        ]
    )
    report = await probe(adapter(server))
    c = report["checks"]
    assert c["list_models"]["configured_model_listed"] is False
    assert c["json_schema"]["ok"] is False and "HTTP 400" in c["json_schema"]["error"]
    assert c["tool_calling"]["ok"] is False
    assert report["recommendation"]["MODEL_STRUCTURED_OUTPUT"] == "prompt"


def test_provider_schema_drops_discriminator() -> None:
    from heipy.models.openai_compat import provider_schema
    from heipy.tools.finance import CalculateInput

    schema = CalculateInput.model_json_schema()
    assert "discriminator" in json.dumps(schema)
    assert "discriminator" not in json.dumps(provider_schema(schema))


async def test_json_schema_rejected_by_provider_falls_back_to_prompt() -> None:
    server = FakeServer(
        [httpx.Response(400, text="unsupported schema"), ok(completion('{"n": 1}'))]
    )
    out = await adapter(server, structured_mode="json_schema").generate_structured(
        REQ, {"type": "object"}
    )
    assert out.data == {"n": 1}
    assert "response_format" not in server.body(1)


async def test_rejected_native_reply_is_explained() -> None:
    empty = completion("", usage=(10, 200))
    empty["choices"][0]["finish_reason"] = "length"
    server = FakeServer([ok(empty), ok(completion('{"n": 1}'))])
    out = await adapter(server, structured_mode="json_schema").generate_structured(
        REQ, {"type": "object"}
    )
    assert out.attempts == 2
    assert "finish_reason=length" in out.rejected[0] and "reply_chars=0" in out.rejected[0]


async def test_rate_limit_waits_and_retries() -> None:
    waits: list[float] = []

    async def sleep(s: float) -> None:
        waits.append(s)

    limited = httpx.Response(429, text="Rate limit exceeded")
    server = FakeServer(
        [limited, httpx.Response(429, headers={"Retry-After": "7"}), ok(completion("Hi"))]
    )
    a = adapter(server)
    a._sleep = sleep
    assert (await a.generate(REQ)).text == "Hi"
    assert waits == [2.0, 7.0] and len(server.requests) == 3


async def test_rate_limit_gives_up_with_the_limits() -> None:
    async def sleep(s: float) -> None:
        pass

    headers = {"X-RateLimit-Limit-Requests": "30", "Retry-After": "120"}
    server = FakeServer([httpx.Response(429, headers=headers, text="Rate limit")] * 4)
    a = adapter(server)
    a._sleep = sleep
    with pytest.raises(ModelError, match="after 3 retries") as exc:
        await a.generate(REQ)
    assert exc.value.retryable and "x-ratelimit-limit-requests" in str(exc.value).lower()
    assert a._rate_limit_wait(httpx.Response(429, headers=headers), 0) == 30.0  # capped
