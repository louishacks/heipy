"""Units that tools declare on their fields, so text never confuses 0.0284 with 2.84 %.

Measured live (2026-12-07): Apertus wrote "l'inflation a été de 0.0284 %" for a change of
0.0284 (2.84 %) and "GDP grew by 0.0151". The figure was in the data, so the number check
accepted it; only its unit was wrong.

A tool marks a field with `Field(json_schema_extra=RATIO)` (or `Annotated[float, RATIO_FIELD]`),
and the keys of a free-form map with `Field(json_schema_extra={"units": {"cagr": "ratio"}})`.
`units_of(schema)` reads those marks from a JSON Schema; `peritus.facts` then renders a
ratio only as a percentage, and `peritus.grounding` refuses a ratio typed as a plain
decimal or with a percent sign it does not have.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field

RATIO: dict[str, Any] = {"unit": "ratio"}  # 0.0284 means 2.84 %
RATIO_FIELD = Field(json_schema_extra=RATIO)


def units_of(schema: dict[str, Any] | None) -> dict[str, str]:
    """Field name -> declared unit, for every property of a JSON Schema and its $defs.
    A name declared with two different units is left out."""
    found: dict[str, str] = {}
    conflicts: set[str] = set()

    def note(name: str, unit: str) -> None:
        if found.get(name, unit) != unit:
            conflicts.add(name)
        found[name] = unit

    def unit_in(prop: Any) -> str | None:
        if not isinstance(prop, dict):
            return None
        unit = prop.get("unit")
        if isinstance(unit, str):
            return unit
        for key in ("anyOf", "oneOf", "allOf"):
            for branch in prop.get(key, []):
                u = unit_in(branch)
                if u:
                    return u
        for key in ("items", "additionalProperties"):
            u = unit_in(prop.get(key))
            if u:
                return u
        return None

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for name, prop in (node.get("properties") or {}).items():
                u = unit_in(prop)
                if u:
                    note(name, u)
                # A free-form map names the units of its keys: {"units": {"cagr": "ratio"}}.
                keyed = prop.get("units") if isinstance(prop, dict) else None
                for key, unit in (keyed or {}).items():
                    note(key, unit)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema or {})
    return {k: v for k, v in found.items() if k not in conflicts}
