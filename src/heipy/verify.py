"""Building blocks for the independent second computation that every computing tool has.

- `exact(x)`: the exact fraction of a number as written (0.1 -> 1/10), so a recomputation
  does not share the float or Decimal rounding of the main computation.
- `Tolerance`: how far the two computations may differ (absolute, relative or both).
- `check(...)`: compares one expected value with one actual value.
- `Verification`: the common output of `*.verify` tools; a workflow requires agreement with
  the built-in schema `verified` (`validate: {schema: verified, data: ...}`).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any

from pydantic import BaseModel, Field

Number = int | float | str | Decimal | Fraction

# The schema a workflow uses to require that a *.verify tool agreed.
VERIFIED_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Independent recomputation agrees",
    "type": "object",
    "properties": {"consistent": {"const": True}},
    "required": ["consistent"],
}


def exact(x: Number) -> Fraction:
    """Exact fraction of a number as written: floats go through their shortest repr."""
    if isinstance(x, bool):
        raise TypeError("exact() takes a number, not a bool")
    if isinstance(x, Fraction):
        return x
    if isinstance(x, float | Decimal):
        return Fraction(str(x))
    return Fraction(x)


@dataclass(frozen=True)
class Tolerance:
    """Allowed difference: the larger of `absolute` and `relative` x |expected|."""

    absolute: float = 0.0
    relative: float = 0.0

    def limit(self, expected: float) -> float:
        return max(self.absolute, self.relative * abs(expected))


HALF_CENTIME = Tolerance(absolute=0.005)  # both sides round to the centime only at the end
EXACT = Tolerance()


class Check(BaseModel):
    name: str
    expected: float
    actual: float
    abs_difference: float
    tolerance: float
    ok: bool


def check(name: str, expected: Number, actual: Number, tolerance: Tolerance) -> Check:
    e, a = float(exact(expected)), float(exact(actual))
    diff = abs(e - a)
    limit = tolerance.limit(e)
    return Check(
        name=name, expected=e, actual=a, abs_difference=diff, tolerance=limit, ok=diff <= limit
    )


class Verification(BaseModel):
    consistent: bool = Field(description="True when every check and condition holds.")
    checks: list[Check]
    failed_conditions: list[str] = Field(
        default_factory=list, description="Non-numeric conditions that did not hold."
    )
    method: str


def verification(
    checks: list[Check], method: str, *, conditions: dict[str, bool] | None = None
) -> Verification:
    failed = [name for name, ok in (conditions or {}).items() if not ok]
    return Verification(
        consistent=all(c.ok for c in checks) and not failed,
        checks=checks,
        failed_conditions=failed,
        method=method,
    )
