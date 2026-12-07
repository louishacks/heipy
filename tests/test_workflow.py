from __future__ import annotations

import asyncio

import pytest

from peritus.errors import PeritusError, ToolError, WorkflowError
from peritus.workflow import find_references, resolve, run_with_policy

SCOPE = {
    "inputs": {"name": "Geneva", "years": [2016, 2024], "rate": 0.05},
    "calc": {"output": {"value": 1.5, "rows": [{"x": 1}, {"x": 2}]}},
}


def test_whole_reference_keeps_type() -> None:
    assert resolve("${inputs.rate}", SCOPE) == 0.05
    assert resolve("${inputs.years}", SCOPE) == [2016, 2024]
    assert resolve("${calc.output}", SCOPE) == SCOPE["calc"]["output"]


def test_list_index_and_nested() -> None:
    assert resolve("${calc.output.rows.1.x}", SCOPE) == 2
    assert resolve({"a": ["${inputs.name}", 3]}, SCOPE) == {"a": ["Geneva", 3]}


def test_embedded_reference_is_text() -> None:
    assert resolve("Canton ${inputs.name}: ${calc.output.value}", SCOPE) == "Canton Geneva: 1.5"


def test_non_reference_strings_untouched() -> None:
    assert resolve("$5 and {braces} and ${", SCOPE) == "$5 and {braces} and ${"


@pytest.mark.parametrize(
    "ref",
    ["${unknown.output}", "${calc.value}", "${calc.output.missing}", "${calc.output.rows.9}"],
)
def test_bad_references(ref: str) -> None:
    with pytest.raises(WorkflowError):
        resolve(ref, SCOPE)


def test_expressions_are_not_evaluated() -> None:
    # Anything that is not a dotted name is not a reference and stays literal text.
    assert resolve("${__import__('os').system('x')}", SCOPE) == "${__import__('os').system('x')}"
    assert resolve("${inputs.rate * 2}", SCOPE) == "${inputs.rate * 2}"


def test_find_references() -> None:
    assert sorted(find_references({"a": "${inputs.x}", "b": ["${calc.output}"]})) == [
        "calc",
        "inputs",
    ]


async def test_policy_retries_transient_failures() -> None:
    calls = {"n": 0}

    async def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise ToolError("try again", retryable=True)
        return "ok"

    result, attempts = await run_with_policy(flaky, timeout_s=1, retries=2, retry_delay_s=0)
    assert (result, attempts) == ("ok", 3)


async def test_policy_does_not_retry_permanent_failures() -> None:
    calls = {"n": 0}

    async def broken() -> None:
        calls["n"] += 1
        raise ToolError("no")

    with pytest.raises(ToolError):
        await run_with_policy(broken, timeout_s=1, retries=3, retry_delay_s=0)
    assert calls["n"] == 1


async def test_policy_timeout() -> None:
    async def slow() -> None:
        await asyncio.sleep(1)

    with pytest.raises(PeritusError, match="timed out"):
        await run_with_policy(slow, timeout_s=0.05, retries=0, retry_delay_s=0)


def test_step_retry_delay() -> None:
    from peritus.trace import Redactor
    from peritus.workflow import Step, WorkflowExecutor

    step = Step(id="s", tool="x", retries=2, retry_delay_s=15)
    plain = Step(id="p", tool="x")
    ex = WorkflowExecutor(None, None, Redactor([]))  # type: ignore[arg-type]
    assert ex._delay(step) == 15 and ex._delay(plain) == 0.5
    fast = WorkflowExecutor(None, None, Redactor([]), retry_delay_s=0)  # type: ignore[arg-type]
    assert fast._delay(step) == 0
