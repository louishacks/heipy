"""Facts and placeholder answers: the model writes figures as `{fact_id}`, Python fills them.

Measured live (2026-12-07): when Apertus wrote figures itself, it summed three amounts
wrongly and dropped a digit while reformatting 42560.0. So the model should not type
figures at all:

- `facts(context)` turns the data given to a model step into labelled facts, each with an
  exact value and a formatted text: every number in the data, the totals of lists (the
  sum of a list of contributions, of a list of values), and a percent form of rates.
- `render(text, facts)` replaces each `{fact_id}` in the model's text with the fact's
  formatted value and lists unknown placeholders.

Formatting is Swiss: 42'560.00, 8.1 %. The number check of `peritus.grounding` still runs on
the rendered text, so a figure typed by hand must still come from the data.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

MAX_FACTS = 300
MAX_LIST = 50  # longer lists contribute their total only
_NAME_KEYS = ("item", "name", "label", "kind", "operation", "id", "code", "region", "currency")
_RATE = re.compile(r"(rate|ratio|share|percent|pct|growth|inflation)", re.I)
_PLAIN = re.compile(r"(year|age|count|^n$|_n$|number|periods|salaries|children|digits|id$)", re.I)
_NOT_ADDITIVE = re.compile(r"(base|rate|threshold|limit|max|min|price|ratio|share)", re.I)
PLACEHOLDER = re.compile(r"\{([a-z0-9_]+(?:\.[a-z0-9_]+)*)\}")


class Fact(BaseModel):
    id: str
    value: float
    text: str
    derived: str | None = None  # how it was computed, for totals and percent forms


def _slug(value: Any) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_")
    return s[:40] or "x"


def _grouped(x: float, decimals: int) -> str:
    return f"{x:,.{decimals}f}".replace(",", "'")


def format_number(key: str, value: float) -> str:
    """Swiss display: 42'560.00 for amounts, 2026 for years, 0.7259 for small ratios."""
    whole = value == int(value) and abs(value) < 1e15
    if _PLAIN.search(key) and whole:
        return str(int(value))
    if _looks_money(key) and abs(value) >= 1:
        return _grouped(value, 2)
    if whole:
        return _grouped(value, 0)
    if abs(value) >= 100:
        return _grouped(value, 2)
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _looks_money(key: str) -> bool:
    return bool(re.search(r"(amount|salary|cost|price|value|total|net|gross|tax|vat|annual|"
                          r"per_salary|result|capital|principal|payment|turnover|base)", key, re.I))  # fmt: skip


def _percent(value: float) -> str:
    text = f"{value * 100:.4f}".rstrip("0").rstrip(".")
    return f"{text} %"


def _list_key(item: dict[str, Any], index: int) -> str:
    for k in _NAME_KEYS:
        v = item.get(k)
        if isinstance(v, str) and v:
            return _slug(v)
    return str(index)


def facts(context: dict[str, Any]) -> dict[str, Fact]:
    """Facts of a model step's data, in a stable order. Ids are dotted paths such as
    `calculate.net_annual` or `calculate.employer_contributions.ahv_iv_eo.annual`."""
    out: dict[str, Fact] = {}

    def add(fid: str, key: str, value: float, derived: str | None = None) -> None:
        if len(out) >= MAX_FACTS or fid in out:
            return
        out[fid] = Fact(id=fid, value=value, text=format_number(key, value), derived=derived)
        if _RATE.search(key) and abs(value) <= 1 and value != 0:
            pid = f"{fid}_pct"
            if pid not in out and len(out) < MAX_FACTS:
                out[pid] = Fact(id=pid, value=value * 100, text=_percent(value), derived="x 100")

    def walk(value: Any, path: str, key: str) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, int | float):
            add(path, key, float(value))
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(v, f"{path}.{_slug(k)}", str(k))
        elif isinstance(value, list):
            numbers = [v for v in value if isinstance(v, int | float) and not isinstance(v, bool)]
            if numbers and len(numbers) == len(value):
                if len(value) <= MAX_LIST:
                    for i, v in enumerate(value):
                        add(f"{path}.{i}", key, float(v))
                add(f"{path}.total", key, float(sum(numbers)), derived="sum of the list")
                return
            dicts = [v for v in value if isinstance(v, dict)]
            if dicts and len(dicts) == len(value):
                if len(value) <= MAX_LIST:
                    seen: set[str] = set()
                    for i, item in enumerate(dicts):
                        name = _list_key(item, i)
                        name = name if name not in seen else f"{name}_{i}"
                        seen.add(name)
                        walk(item, f"{path}.{name}", key)
                fields = {
                    k
                    for item in dicts
                    for k, v in item.items()
                    if isinstance(v, int | float) and not isinstance(v, bool)
                }
                for f in sorted(fields):
                    # Only amounts add up: never bases, rates or thresholds.
                    if not _looks_money(f) or _NOT_ADDITIVE.search(f):
                        continue
                    if all(isinstance(item.get(f), int | float) for item in dicts):
                        total = float(sum(item[f] for item in dicts))
                        add(f"{path}.total.{_slug(f)}", f, total, derived=f"sum of {f}")

    for name, data in context.items():
        walk(data, _slug(name), name)
    return out


def listing(found: dict[str, Fact]) -> str:
    """One line per fact for the prompt: `{id} = text`."""
    return "\n".join(
        f"{{{f.id}}} = {f.text}" + (f" ({f.derived})" if f.derived else "") for f in found.values()
    )


def render(text: str, found: dict[str, Fact]) -> tuple[str, list[str]]:
    """Replace placeholders with fact texts. Returns the text and unknown placeholder ids."""
    unknown: list[str] = []

    def sub(m: re.Match[str]) -> str:
        fact = found.get(m[1])
        if fact is None:
            unknown.append(m[1])
            return m[0]
        return fact.text

    return PLACEHOLDER.sub(sub, text), unknown
