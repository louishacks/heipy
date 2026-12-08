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
_PLAIN = re.compile(
    r"(year|period|date|age|count|^n$|_n$|number|periods|salaries|children|digits|id$"
    r"|postal|bfs)",  # postal codes and BFS commune numbers are identifiers: 1003, not 1'003
    re.I,
)
_NOT_ADDITIVE = re.compile(r"(base|rate|threshold|limit|max|min|price|ratio|share)", re.I)
PLACEHOLDER = re.compile(r"\{([^{}\n]{1,80})\}")
_ISO_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[T ][\d:.+Z-]*)?$")
_NUMERIC = re.compile(r"^[-+]?[\d'’ .,]+\s*%?$")


class Fact(BaseModel):
    id: str
    value: float | None  # None for dates
    text: str
    unit: str | None = None  # declared by the tool ("ratio": shown as a percentage)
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
    """0.081 -> '8.1' (the model writes the % sign: '{rate_pct} %')."""
    return f"{value * 100:.4f}".rstrip("0").rstrip(".")


def _list_key(item: dict[str, Any], index: int) -> str:
    for k in _NAME_KEYS:
        v = item.get(k)
        if isinstance(v, str) and v:
            return _slug(v)
    return str(index)


def facts(
    context: dict[str, Any], units: dict[str, dict[str, str]] | None = None
) -> dict[str, Fact]:
    """Facts of a model step's data, in a stable order. Ids are dotted paths such as
    `calculate.net_annual` or `calculate.employer_contributions.ahv_iv_eo.annual`.
    `units` gives, per context entry, the units its tool declares by field name
    (`peritus.units.units_of`); a ratio is then shown only as a percentage."""
    out: dict[str, Fact] = {}
    declared: dict[str, str] = {}

    def add(
        fid: str, key: str, value: float, derived: str | None = None, unit: str | None = None
    ) -> None:
        if len(out) >= MAX_FACTS or fid in out:
            return
        if unit == "ratio":
            text = f"{_percent(value)} %"
            out[fid] = Fact(id=fid, value=value, text=text, derived=derived, unit=unit)
            return
        out[fid] = Fact(id=fid, value=value, text=format_number(key, value), derived=derived)
        if key not in declared and _RATE.search(key) and abs(value) <= 1 and value != 0:
            pid = f"{fid}_pct"
            if pid not in out and len(out) < MAX_FACTS:
                out[pid] = Fact(
                    id=pid, value=value * 100, text=_percent(value), derived="in percent"
                )

    def walk(value: Any, path: str, key: str, inherited: str | None = None) -> None:
        if isinstance(value, bool) or value is None:
            return
        unit = declared.get(key) or inherited
        if isinstance(value, int | float):
            add(path, key, float(value), unit=unit)
        elif isinstance(value, str):
            m = _ISO_DATE.match(value.strip())
            if m and len(out) < MAX_FACTS and path not in out:
                out[path] = Fact(id=path, value=None, text=m[1])
        elif isinstance(value, dict):
            # A dict that states its own unit ({"result": 0.05, "unit": "ratio"}).
            own = value.get("unit") if value.get("unit") == "ratio" else None
            for k, v in value.items():
                child = own if own and k in ("result", "value") else None
                walk(v, f"{path}.{_slug(k)}", str(k), child or unit)
        elif isinstance(value, list):
            numbers = [v for v in value if isinstance(v, int | float) and not isinstance(v, bool)]
            if numbers and len(numbers) == len(value):
                if len(value) <= MAX_LIST:
                    for i, v in enumerate(value):
                        add(f"{path}.{i}", key, float(v), unit=unit)
                if unit != "ratio":  # rates do not add up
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
                        walk(item, f"{path}.{name}", key, unit)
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
        declared.clear()
        declared.update((units or {}).get(name, {}))
        walk(data, _slug(name), name)
    return out


def listing(found: dict[str, Fact]) -> str:
    """One line per fact for the prompt: `{id} = text`."""
    return "\n".join(
        f"{{{f.id}}} = {f.text}" + (f" ({f.derived})" if f.derived else "") for f in found.values()
    )


def _resolve(name: str, found: dict[str, Fact]) -> Fact | None:
    """A fact by its id, or by the end of its id, or by its last part, when that is
    unambiguous ({check_digits}, {change.retrieved_at} for {sources.0.retrieved_at})."""
    if name in found:
        return found[name]
    for tail in ("." + name, "." + name.rsplit(".", 1)[-1]):
        matches = [f for fid, f in found.items() if fid.endswith(tail)]
        if matches and len({f.text for f in matches}) == 1:
            return matches[0]
    return None


def render(text: str, found: dict[str, Fact]) -> tuple[str, list[str]]:
    """Replace placeholders with fact texts. A number written inside braces ({0.0987}) is
    unwrapped and left to the number check. Returns the text and unknown placeholders."""
    unknown: list[str] = []

    def sub(m: re.Match[str]) -> str:
        name = m[1].strip()
        fact = _resolve(name, found)
        if fact is not None:
            return fact.text
        if _NUMERIC.match(name):
            return name
        unknown.append(name)
        return m[0]

    rendered = PLACEHOLDER.sub(sub, text)
    return re.sub(r"%(\s*%)+", "%", rendered), unknown  # "{rate} %" with a ratio fact
