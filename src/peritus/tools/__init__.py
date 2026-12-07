"""Tool registry and built-in primitives."""

from peritus.tools.registry import Tool, ToolCall, ToolRegistry


def default_registry() -> ToolRegistry:
    """A registry with every built-in primitive. Primitive libraries are added from Phase 2."""
    return ToolRegistry()


__all__ = ["Tool", "ToolCall", "ToolRegistry", "default_registry"]
