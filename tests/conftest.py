from __future__ import annotations

import asyncio
import json
import textwrap
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import BaseModel

from peritus.errors import ToolError
from peritus.result import Source
from peritus.tools import ToolRegistry


def write_skill(
    root: Path,
    name: str,
    *,
    description: str = "Test skill. Use in tests.",
    frontmatter_extra: str = "",
    body: str = "Instructions for the model.",
    spec: dict[str, Any] | None = None,
    files: dict[str, str] | None = None,
) -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    fm = f"name: {name}\ndescription: {description}\n{frontmatter_extra}"
    (d / "SKILL.md").write_text(f"---\n{fm}---\n\n{body}\n", encoding="utf-8")
    if spec is not None:
        (d / "skill.yaml").write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    for rel, content in (files or {}).items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(content), encoding="utf-8")
    return d


class Pair(BaseModel):
    a: float
    b: float


class Number(BaseModel):
    value: float


class Empty(BaseModel):
    pass


class Fetched(BaseModel):
    rows: list[int]
    sources: list[Source]


def make_tools() -> ToolRegistry:
    reg = ToolRegistry()
    state = {"flaky_calls": 0}

    @reg.tool("math.add", description="Add two numbers.")
    def add(p: Pair) -> Number:
        return Number(value=p.a + p.b)

    @reg.tool("math.multiply")
    async def multiply(p: Pair) -> Number:
        """Multiply two numbers."""
        return Number(value=p.a * p.b)

    @reg.tool("test.slow")
    async def slow(p: Empty) -> Number:
        await asyncio.sleep(5)
        return Number(value=0)

    @reg.tool("test.flaky")
    def flaky(p: Empty) -> Number:
        state["flaky_calls"] += 1
        if state["flaky_calls"] < 3:
            raise ToolError("temporary failure", retryable=True)
        return Number(value=state["flaky_calls"])

    @reg.tool("test.broken")
    def broken(p: Empty) -> Number:
        raise ToolError("permanent failure")

    @reg.tool("test.bad_output")
    def bad_output(p: Empty) -> Number:
        return {"value": "not a number"}  # type: ignore[return-value]

    @reg.tool("data.fetch", kind="retrieved", network=True)
    def fetch(p: Empty) -> Fetched:
        return Fetched(
            rows=[1, 2, 3],
            sources=[
                Source(
                    url="https://example.org/data",
                    institution="Example Office",
                    licence="CC-BY-4.0",
                )
            ],
        )

    reg.state = state  # type: ignore[attr-defined]
    return reg


@pytest.fixture
def tools() -> ToolRegistry:
    return make_tools()


SUM_SCHEMA = {
    "type": "object",
    "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
    "required": ["a", "b"],
    "additionalProperties": False,
}


def workflow_skill(root: Path, name: str = "adder", **overrides: Any) -> Path:
    spec: dict[str, Any] = {
        "inputs": SUM_SCHEMA,
        "outputs": {
            "type": "object",
            "properties": {"value": {"type": "number", "minimum": 0}},
            "required": ["value"],
        },
        "tools": ["math.add", "math.multiply"],
        "workflow": [
            {"id": "total", "tool": "math.add", "input": {"a": "${inputs.a}", "b": "${inputs.b}"}},
            {
                "id": "double",
                "tool": "math.multiply",
                "input": {"a": "${total.output.value}", "b": 2},
            },
            {"id": "check", "validate": {"schema": "outputs", "data": "${double.output}"}},
            {
                "id": "explain",
                "llm": {"prompt": "explain.md", "context": ["inputs", "double"]},
                "optional": True,
            },
        ],
    }
    spec.update(overrides)
    return write_skill(
        root,
        name,
        spec=spec,
        files={"explain.md": "Explain the result in one sentence."},
    )


def dump(obj: Any) -> str:
    return json.dumps(obj)
