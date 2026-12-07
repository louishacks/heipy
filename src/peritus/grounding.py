"""Number check for generated text: every figure in a model's answer must come from the data
it was given (tool outputs and inputs) or from the user's request.

A figure counts as supported when it equals a number of the data, possibly rounded to the
precision it is written with (26'533 or 26'532.98 for 26532.977), or written as a
percentage of a decimal rate (8.1 % for 0.081) or the reverse. Numbers inside text values
of the data ("CHF 26'532.98", "2026-12-07") count too, as do negative values written
without their sign, amounts written with a scale word as in the data ("800'337.32
millions") and the years just before and after those of the data ("compared with 2022").
Whole numbers from 0 to 12 written alone are allowed as wording ("3 steps", "12 months").

Citations of an existing article of the CC, CO or CP ("art. 335c CO", `peritus.law`) are
not figures; a citation of an article the code does not have is refused like an invented
figure.

Values that a tool declares as ratios (`peritus.units`) must be written as percentages:
0.0284 written "0.0284" or "0.0284 %" is refused, "2.84 %" passes.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from peritus import law, normalize

SMALL_WHOLE = 12
YEARS = (1900, 2100)


def data_numbers(value: Any, percent_as_decimal: bool = True) -> list[float]:
    """Every number in a JSON-like value, including numbers written inside strings.
    Without `percent_as_decimal`, "1.51 %" in a string gives 1.51 only, not 0.0151."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, str):
        mentions = normalize.find(value)
        if not percent_as_decimal:
            return [
                m.value * 100 for m in mentions if m.kind == "percent" and m.value is not None
            ] + (normalize.grounding_values([m for m in mentions if m.kind != "percent"]))
        return normalize.grounding_values(mentions)
    if isinstance(value, dict):
        return [n for v in value.values() for n in data_numbers(v, percent_as_decimal)]
    if isinstance(value, list | tuple):
        return [n for v in value for n in data_numbers(v, percent_as_decimal)]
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


def _ratio_misread(
    m: normalize.Mention, decimals: int, ratios: list[float], plain: list[float]
) -> bool:
    """A ratio written as a plain decimal ("grew by 0.0151") or with a percent sign it does
    not have ("0.0284 %" for 0.0284), unless a non-ratio datum has that value too."""
    if m.value is None or m.kind not in ("number", "percent"):
        return False
    written = m.value * 100 if m.kind == "percent" else m.value
    if written == 0 or abs(written) >= 1 or _matches(written, decimals, plain):
        return False
    ratio = [r for r in ratios if r != 0]
    return _matches(abs(written), decimals, [abs(r) for r in ratio])


def unsupported_numbers(
    text: str,
    data: Any,
    request: str | None = None,
    today: dt.date | None = None,
    ratios: list[float] | None = None,
) -> list[str]:
    """Figures written in `text` that neither the data nor the request supports. `ratios`
    are the data values declared as ratios: they must be written as percentages."""
    known = data_numbers(data)
    ratio_set = set(ratios or [])
    # Data a ratio could hide behind: numbers, but not the decimal form of "1.51 %" texts.
    plain = data_numbers(data, percent_as_decimal=False) if ratio_set else []
    for r in ratios or []:  # each ratio once: an equal non-ratio datum still counts
        if r in plain:
            plain.remove(r)
    if request:
        asked = normalize.grounding_values(normalize.find(request, today))
        known += asked
        plain += asked  # the user's own figures may be echoed as written
    known += [k * 100 for k in known] + [k / 100 for k in known]
    known += [-k for k in known]  # "reduces VAT by CHF 4'179.19" for a result of -4179.19
    years = [k for k in known if k == int(k) and YEARS[0] <= k <= YEARS[1]]
    if years:  # "compared with 2022" next to a 2023 value: the year before or after
        known += [min(years) - 1, max(years) + 1]
    unsupported: list[str] = law.unknown_citations(text)
    for start, end in law.cited_spans(text):
        text = text[:start] + " " * (end - start) + text[end:]
    for m in normalize.find(text, today):
        if m.relative:
            continue
        small = m.value is not None and m.value == int(m.value) and 0 <= m.value <= SMALL_WHOLE
        if m.kind == "number" and small:
            continue
        if ratio_set and _ratio_misread(m, _decimals(m.text), list(ratio_set), plain):
            unsupported.append(m.text)
            continue
        if m.value is not None:
            written = m.value * 100 if m.kind == "percent" else m.value
            if not (
                _matches(written, _decimals(m.text), known)
                or _matches(m.value, _decimals(m.text) + 2, known)
                or (m.written is not None and _matches(m.written, _decimals(m.text), known))
            ):
                unsupported.append(m.text)
            continue
        values = normalize.grounding_values([m])
        if not all(_matches(v, 0, known) for v in values):
            unsupported.append(m.text)
    return unsupported
