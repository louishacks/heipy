"""Number check for generated text: every figure in a model's answer must come from the data
it was given (tool outputs and inputs) or from the user's request.

A figure counts as supported when it equals a number of the data, possibly rounded to the
precision it is written with (26'533 or 26'532.98 for 26532.977), or written as a
percentage of a decimal rate (8.1 % for 0.081) or the reverse. Numbers inside text values
of the data ("CHF 26'532.98", "2026-12-07") count too. Whole numbers from 0 to 12 written
alone are allowed as wording ("3 steps", "12 months").
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from peritus import normalize

SMALL_WHOLE = 12


def data_numbers(value: Any) -> list[float]:
    """Every number in a JSON-like value, including numbers written inside strings."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, str):
        return normalize.grounding_values(normalize.find(value))
    if isinstance(value, dict):
        return [n for v in value.values() for n in data_numbers(v)]
    if isinstance(value, list | tuple):
        return [n for v in value for n in data_numbers(v)]
    return []


def _decimals(text: str) -> int:
    """Decimals written in a number's text ("1'234.50" -> 2, "8,1 %" -> 1, "26'533" -> 0)."""
    digits = text.replace("'", "").replace("’", "").replace(" ", "")
    for sep in (".", ","):
        head, _, tail = digits.rpartition(sep)
        if head and tail[:1].isdigit():
            run = len(tail) - len(tail.lstrip("0123456789"))
            if sep == "," and run == 3 and "." not in digits:
                return 0  # 10,000: a thousands separator
            return run
    return 0


def _matches(x: float, decimals: int, known: list[float]) -> bool:
    tol = 0.5 * 10**-decimals + 1e-9 * max(1.0, abs(x))
    return any(abs(x - k) <= tol for k in known)


def unsupported_numbers(
    text: str, data: Any, request: str | None = None, today: dt.date | None = None
) -> list[str]:
    """Figures written in `text` that neither the data nor the request supports."""
    known = data_numbers(data)
    if request:
        known += normalize.grounding_values(normalize.find(request, today))
    known += [k * 100 for k in known] + [k / 100 for k in known]
    unsupported: list[str] = []
    for m in normalize.find(text, today):
        if m.relative:
            continue
        small = m.value is not None and m.value == int(m.value) and 0 <= m.value <= SMALL_WHOLE
        if m.kind == "number" and small:
            continue
        if m.value is not None:
            written = m.value * 100 if m.kind == "percent" else m.value
            if not (
                _matches(written, _decimals(m.text), known)
                or _matches(m.value, _decimals(m.text) + 2, known)
            ):
                unsupported.append(m.text)
            continue
        values = normalize.grounding_values([m])
        if not all(_matches(v, 0, known) for v in values):
            unsupported.append(m.text)
    return unsupported
