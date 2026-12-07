"""Tool registry and built-in primitives."""

from peritus.tools.registry import Tool, ToolCall, ToolRegistry


def default_registry() -> ToolRegistry:
    """A registry with every built-in primitive."""
    from peritus.tools import data, finance, stats, swiss

    registry = ToolRegistry()
    finance.register(registry)
    stats.register(registry)
    data.register(registry)
    swiss.register(registry)
    return registry


__all__ = ["Tool", "ToolCall", "ToolRegistry", "default_registry"]
