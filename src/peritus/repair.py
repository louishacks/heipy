"""Deterministic repairs of extracted inputs, applied by the router before its checks.

Built from the misses of live runs D and E (2026-12-07), where every Apertus error came from
reading the request, not from the computation:

- Identifiers are copied by Python. A text input holding a long reference (QR reference,
  IBAN, any run of 10 or more digits) must be one of the identifiers written in the request.
  Apertus turned "00000000000000000000012345" into "000000000000000000000123459876". When
  exactly one identifier of the same kind is in the request, Python puts it back;
  otherwise the input is reported as ungrounded.
- Category lexicons. A skill may declare, in `skill.yaml`, terms that fix the value of an
  input (`livres` -> `category: reduced`, `sans but lucratif` -> `nonprofit: true`). When the
  request contains terms for exactly one value of a field, and the chosen operation has that
  field, Python sets it. Apertus used the standard VAT rate for "uniquement des livres".
- Dates read by Python. When the chosen operation has one date input, the model left it
  out, and the request names exactly one date, month, quarter or year, Python fills it
  (a period gives its last day, a year its 31 December). Run F: Apertus omitted the date
  of 5 VAT requests, twice each.
- Operations of a schema, listed for guided re-extraction (see `peritus.routing`).
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from peritus import normalize

MIN_ID_DIGITS = 10
_DIGIT_RUN = re.compile(
    r"(?<![\w.,'’])\d(?:[ \u00a0]?\d){" + str(MIN_ID_DIGITS - 1) + r",}(?![\w.,'’]\d)"
)
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[  ]?[A-Z0-9]){11,30}\b")
_RF = re.compile(r"\bRF\d{2}(?:[  ]?[A-Z0-9]){1,21}\b", re.I)
PLURAL = r"(?:s|es|n|en|e|er|i)?"


class LexiconEntry(BaseModel):
    """Terms of the request that set one input field to one value."""

    model_config = ConfigDict(extra="forbid")
    field: str
    value: str | bool | int | float
    terms: list[str] = Field(min_length=1)
    source: str | None = None  # the rule the terms come from (law article, standard)


def _compact(text: str) -> str:
    return re.sub(r"[\s ]", "", text).upper()


def identifiers(text: str) -> list[str]:
    """Identifiers written in a request, without spaces: IBANs, RF references and runs of
    10 or more digits (QR references, account numbers)."""
    found: list[str] = []
    for pattern in (_IBAN, _RF, _DIGIT_RUN):
        for m in pattern.finditer(text):
            value = _compact(m.group())
            if not any(value in f for f in found):
                found.append(value)
    return found


def _kind(value: str) -> str:
    return "digits" if value.isdigit() else "alnum"


def _looks_identifier(value: str) -> bool:
    compact = _compact(value)
    return compact.isalnum() and sum(c.isdigit() for c in compact) >= MIN_ID_DIGITS


def restore_identifiers(inputs: Any, query: str) -> tuple[Any, list[str], list[str]]:
    """Inputs with mangled identifiers replaced by the request's own, the paths changed and
    the paths that hold an identifier found nowhere in the request."""
    known = identifiers(query)
    changed: list[str] = []
    unknown: list[str] = []

    def fix(value: Any, path: str) -> Any:
        if isinstance(value, dict):
            return {k: fix(v, f"{path}.{k}" if path else k) for k, v in value.items()}
        if isinstance(value, list):
            return [fix(v, f"{path}.{i}") for i, v in enumerate(value)]
        if not isinstance(value, str) or not _looks_identifier(value):
            return value
        compact = _compact(value)
        if any(compact in k for k in known):
            return value  # copied correctly (maybe a part, such as the 26-digit base)
        same = [k for k in known if _kind(k) == _kind(compact)]
        if len(same) == 1:
            changed.append(path)
            return same[0]
        unknown.append(path)
        return value

    return fix(inputs, ""), changed, unknown


def _term_pattern(term: str) -> re.Pattern[str]:
    """Whole words with plural endings. A capitalised term of 5 letters or more (a German
    noun) also starts a compound: `Zeitung` matches `Zeitungsabo` (run F, h-vat-02), while
    `Buch` does not match `Buchhaltung`."""
    if term[:1].isupper() and len(term) >= 5 and term.isalpha():
        return re.compile(r"(?<!\w)" + re.escape(term), re.I)
    return re.compile(r"(?<!\w)" + re.escape(term) + PLURAL + r"(?!\w)", re.I)


def lexicon_matches(entries: list[LexiconEntry], query: str) -> dict[str, tuple[Any, str]]:
    """Field -> (value, term found) for fields whose terms in the request all point to one
    value. A field with terms for two different values is left out."""
    seen: dict[str, dict[str, tuple[Any, str]]] = {}
    for entry in entries:
        for term in entry.terms:
            if _term_pattern(term).search(query):
                seen.setdefault(entry.field, {})[repr(entry.value)] = (entry.value, term)
                break
    return {f: next(iter(v.values())) for f, v in seen.items() if len(v) == 1}


def operations_of(schema: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """For a schema that is a union of variants told apart by a constant `operation`, each
    operation's properties and required fields."""
    if not schema:
        return {}
    defs = schema.get("$defs", {})
    out: dict[str, dict[str, Any]] = {}

    def visit(node: Any) -> None:
        if not isinstance(node, dict):
            return
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            node = defs.get(ref.removeprefix("#/$defs/"), {})
        op = (node.get("properties") or {}).get("operation", {})
        if isinstance(op, dict) and "const" in op:
            out[str(op["const"])] = {
                "properties": node.get("properties", {}),
                "required": node.get("required", []),
            }
            return
        for key in ("oneOf", "anyOf"):
            for branch in node.get(key, []):
                visit(branch)

    visit(schema)
    return out


def accepts(schema: dict[str, Any] | None, inputs: dict[str, Any], field: str) -> bool:
    """Whether the operation chosen in `inputs` (or the plain schema) has `field`."""
    ops = operations_of(schema)
    if ops:
        op = ops.get(str(inputs.get("operation")))
        return op is not None and field in op["properties"]
    return field in ((schema or {}).get("properties") or {})


def apply_lexicon(
    entries: list[LexiconEntry], schema: dict[str, Any] | None, inputs: Any, query: str
) -> tuple[Any, list[str]]:
    """Inputs with lexicon values set at the top level, and a note per change."""
    if not entries or not isinstance(inputs, dict):
        return inputs, []
    notes: list[str] = []
    out = dict(inputs)
    for field, (value, term) in lexicon_matches(entries, query).items():
        if accepts(schema, out, field) and out.get(field) != value:
            notes.append(f"{field}: {out.get(field)!r} -> {value!r} ('{term}')")
            out[field] = value
    return out, notes


def operations_listing(schema: dict[str, Any] | None) -> str:
    """One line per operation: `name(required*, optional)`."""
    lines = []
    for name, op in operations_of(schema).items():
        fields = [
            f + ("*" if f in op["required"] else "") for f in op["properties"] if f != "operation"
        ]
        lines.append(f"- {name}({', '.join(fields)})")
    return "\n".join(lines)


YEARS = (1900, 2100)


def request_dates(query: str, today: dt.date | None = None) -> list[dt.date]:
    """Distinct dates a request names: a date, the last day of a month, quarter or year
    range, or the 31 December of a year written alone."""
    found: list[dt.date] = []
    for m in normalize.find(query, today):
        if m.relative:
            continue
        if m.kind == "date" and m.date is not None:
            d = m.date
        elif m.kind == "period" and m.period_end is not None:
            d = m.period_end
        elif (
            m.kind == "number"
            and m.value is not None
            and m.value == int(m.value)
            and YEARS[0] <= m.value <= YEARS[1]
        ):
            d = dt.date(int(m.value), 12, 31)
        else:
            continue
        if d not in found:
            found.append(d)
    return found


def _is_date(prop: Any) -> bool:
    if not isinstance(prop, dict):
        return False
    if prop.get("format") == "date":
        return True
    return any(_is_date(b) for b in prop.get("anyOf", []) + prop.get("oneOf", []))


def date_fields(schema: dict[str, Any] | None, inputs: dict[str, Any]) -> list[str]:
    """Date inputs of the operation chosen in `inputs` (or of a plain schema)."""
    ops = operations_of(schema)
    if ops:
        op = ops.get(str(inputs.get("operation")))
        props = op["properties"] if op else {}
    else:
        props = (schema or {}).get("properties") or {}
    return [name for name, prop in props.items() if _is_date(prop)]


def required_fields(schema: dict[str, Any] | None, inputs: dict[str, Any]) -> list[str]:
    """Required inputs of the operation chosen in `inputs` (or of a plain schema)."""
    ops = operations_of(schema)
    if ops:
        op = ops.get(str(inputs.get("operation")))
        return list(op["required"]) if op else []
    return list((schema or {}).get("required") or [])


def fill_date(
    schema: dict[str, Any] | None, inputs: Any, query: str, today: dt.date | None = None
) -> tuple[Any, list[str]]:
    """Inputs with their one date field filled from the request when the model left it
    out, and a note per change."""
    if not isinstance(inputs, dict):
        return inputs, []
    fields = date_fields(schema, inputs)
    if len(fields) != 1 or inputs.get(fields[0]) not in (None, ""):
        return inputs, []
    dates = request_dates(query, today)
    if len(dates) != 1:
        return inputs, []
    return {**inputs, fields[0]: dates[0].isoformat()}, [
        f"{fields[0]}: {dates[0].isoformat()} read in the request"
    ]


def without_operation(schema: dict[str, Any] | None, operation: str) -> dict[str, Any] | None:
    """The schema with one operation removed from its top-level union, or None when that
    would leave fewer than one operation (or the schema has no operations)."""
    if not schema or operation not in operations_of(schema) or len(operations_of(schema)) < 2:
        return None
    defs = schema.get("$defs", {})

    def op_of(branch: Any) -> str | None:
        node = branch
        ref = branch.get("$ref") if isinstance(branch, dict) else None
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            node = defs.get(ref.removeprefix("#/$defs/"), {})
        const = ((node or {}).get("properties") or {}).get("operation", {})
        return str(const["const"]) if isinstance(const, dict) and "const" in const else None

    out = dict(schema)
    if defs:
        out["$defs"] = {k: v for k, v in defs.items() if op_of(v) != operation}
    for key in ("oneOf", "anyOf"):
        if key in out:
            out[key] = [b for b in out[key] if op_of(b) != operation]
    if isinstance(out.get("discriminator"), dict):
        disc = dict(out["discriminator"])
        disc["mapping"] = {k: v for k, v in (disc.get("mapping") or {}).items() if k != operation}
        out["discriminator"] = disc
    return out if operations_of(out) else None
