from __future__ import annotations

import pytest
from pydantic import BaseModel

from peritus.errors import InputValidationError, OutputValidationError, ToolError
from peritus.result import ValueKind
from peritus.skills import Permissions
from peritus.tools import ToolRegistry

from .conftest import Number, Pair


async def test_call_sync_and_async_tools(tools: ToolRegistry) -> None:
    add = await tools.call("math.add", {"a": 2, "b": 3})
    mul = await tools.call("math.multiply", {"a": 2, "b": 3})
    assert add.output == {"value": 5.0}
    assert mul.output == {"value": 6.0}
    assert add.kind is ValueKind.COMPUTED


async def test_input_is_validated(tools: ToolRegistry) -> None:
    with pytest.raises(InputValidationError, match="b"):
        await tools.call("math.add", {"a": 1})


async def test_output_is_validated(tools: ToolRegistry) -> None:
    with pytest.raises(OutputValidationError):
        await tools.call("test.bad_output", {})


async def test_unknown_tool(tools: ToolRegistry) -> None:
    with pytest.raises(ToolError, match="Unknown tool"):
        await tools.call("math.divide", {})


async def test_network_permission_enforced(tools: ToolRegistry) -> None:
    with pytest.raises(ToolError, match="network access"):
        await tools.call("data.fetch", {})
    call = await tools.call("data.fetch", {}, allowed=Permissions(network=True))
    assert call.kind is ValueKind.RETRIEVED
    assert call.sources[0].institution == "Example Office"


def test_description_and_schema(tools: ToolRegistry) -> None:
    info = tools.get("math.multiply").describe()
    assert info["description"] == "Multiply two numbers."
    assert info["input_schema"]["required"] == ["a", "b"]


def test_registration_rules() -> None:
    reg = ToolRegistry()

    @reg.tool("math.add")
    def add(p: Pair) -> Number:
        return Number(value=0)

    with pytest.raises(ValueError, match="already registered"):
        reg.tool("math.add")(add)
    with pytest.raises(ValueError, match="Invalid tool id"):
        reg.tool("Add")(add)
    with pytest.raises(TypeError, match="exactly one"):

        @reg.tool("math.two")
        def two(a: Pair, b: Pair) -> Number:
            return Number(value=0)

    with pytest.raises(TypeError, match="Pydantic model"):

        @reg.tool("math.plain")
        def plain(a: Pair) -> float:
            return 0.0

    class Out(BaseModel):
        x: int

    assert "math.add" in reg and "math.two" not in reg
