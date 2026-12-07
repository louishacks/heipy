"""Registry of the functions the runtime is allowed to execute.

Only functions registered here can run. Skills refer to tools by id; they never ship or
point to arbitrary code. Each tool has typed input and output models (Pydantic), a
description, the kind of value it produces and the permissions it needs.
"""

from __future__ import annotations

import asyncio
import inspect
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, get_type_hints

from pydantic import BaseModel, ValidationError

from peritus.errors import InputValidationError, OutputValidationError, ToolError
from peritus.result import Source, ValueKind
from peritus.skills import Permissions

TOOL_ID = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")


@dataclass(frozen=True)
class Tool:
    id: str
    description: str
    func: Callable[[Any], Any]
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    kind: ValueKind = ValueKind.COMPUTED
    permissions: Permissions = field(default_factory=Permissions)

    @property
    def is_async(self) -> bool:
        return inspect.iscoroutinefunction(self.func)

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "kind": self.kind.value,
            "permissions": self.permissions.model_dump(),
            "input_schema": self.input_model.model_json_schema(),
            "output_schema": self.output_model.model_json_schema(),
        }


@dataclass
class ToolCall:
    output: dict[str, Any]
    kind: ValueKind
    sources: list[Source]


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> Tool:
        if not TOOL_ID.match(tool.id):
            raise ValueError(f"Invalid tool id '{tool.id}' (expected e.g. 'finance.future_value')")
        if tool.id in self._tools:
            raise ValueError(f"Tool '{tool.id}' is already registered")
        self._tools[tool.id] = tool
        return tool

    def tool(
        self,
        id: str,
        *,
        description: str | None = None,
        kind: ValueKind | str = ValueKind.COMPUTED,
        network: bool = False,
        filesystem: bool = False,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Register a function `f(params: InputModel) -> OutputModel` as a tool."""

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            input_model, output_model = _models_of(func)
            self.register(
                Tool(
                    id=id,
                    description=(description or inspect.getdoc(func) or "").strip(),
                    func=func,
                    input_model=input_model,
                    output_model=output_model,
                    kind=ValueKind(kind),
                    permissions=Permissions(network=network, filesystem=filesystem),
                )
            )
            return func

        return decorator

    def get(self, tool_id: str) -> Tool:
        try:
            return self._tools[tool_id]
        except KeyError:
            raise ToolError(f"Unknown tool '{tool_id}'") from None

    def list(self) -> list[Tool]:
        return sorted(self._tools.values(), key=lambda t: t.id)

    def __contains__(self, tool_id: str) -> bool:
        return tool_id in self._tools

    def check_allowed(self, tool: Tool, allowed: Permissions) -> None:
        if tool.permissions.network and not allowed.network:
            raise ToolError(
                f"Tool '{tool.id}' needs network access, which the skill does not allow"
            )
        if tool.permissions.filesystem and not allowed.filesystem:
            raise ToolError(
                f"Tool '{tool.id}' needs filesystem access, which the skill does not allow"
            )

    async def call(
        self, tool_id: str, payload: dict[str, Any], *, allowed: Permissions | None = None
    ) -> ToolCall:
        tool = self.get(tool_id)
        self.check_allowed(tool, allowed or Permissions())

        try:
            params = tool.input_model.model_validate(payload)
        except ValidationError as exc:
            raise InputValidationError(f"Invalid input for '{tool_id}': {_short(exc)}") from exc

        if tool.is_async:
            raw = await tool.func(params)
        else:
            # Sync tools run in a worker thread so the workflow timeout still applies.
            raw = await asyncio.to_thread(tool.func, params)

        try:
            result = (
                raw if isinstance(raw, tool.output_model) else tool.output_model.model_validate(raw)
            )
        except ValidationError as exc:
            raise OutputValidationError(f"Invalid output from '{tool_id}': {_short(exc)}") from exc

        sources = list(getattr(result, "sources", None) or [])
        return ToolCall(
            output=result.model_dump(mode="json"),
            kind=tool.kind,
            sources=[s if isinstance(s, Source) else Source.model_validate(s) for s in sources],
        )


def _models_of(func: Callable[..., Any]) -> tuple[type[BaseModel], type[BaseModel]]:
    hints = get_type_hints(func)
    params = [p for p in inspect.signature(func).parameters if p != "return"]
    if len(params) != 1:
        raise TypeError(f"Tool '{func.__name__}' must take exactly one Pydantic model argument")
    input_model, output_model = hints.get(params[0]), hints.get("return")
    for label, model in (("input", input_model), ("return", output_model)):
        if not (isinstance(model, type) and issubclass(model, BaseModel)):
            raise TypeError(f"Tool '{func.__name__}' {label} type must be a Pydantic model")
    return input_model, output_model  # type: ignore[return-value]


def _short(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(map(str, e['loc'])) or '<root>'}: {e['msg']}" for e in exc.errors()
    )
