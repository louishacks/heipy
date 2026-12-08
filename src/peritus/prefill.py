"""Pre-filled forms: the model chooses a skill and fills its form, nothing is computed.

A `Draft` holds the values of one form, where each value comes from (`FieldSource`) and
what deserves a second look (`Doubt`). Provenance is established by Python after the
model answered, against the text the values were read from: a number is "request" only
if the normalizer finds it in the text, a lexicon value names the term that fixed it, a
default says so, and anything else is "model" (chosen by the model with no words of the
text to show for it). The person confirms or corrects the form; `edits` lists what they
changed before the skill runs on the confirmed values.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field

from peritus import catalog, normalize, repair
from peritus.catalog import Form, FormField
from peritus.routing import (
    EXPRESSION_KEY,
    RouteDecision,
    implied_numbers,
    numbers_in,
    ungrounded_values,
)
from peritus.skills import Skill
from peritus.trace import StepTrace, Usage

Origin = Literal["request", "document", "lexicon", "default", "model"]
DoubtKind = Literal[
    "missing",  # a required value is not filled
    "unsupported",  # a value has no words of the text to support it
    "unused",  # the text has numbers that no value uses
    "defaults",  # optional values were left to their defaults
    "repaired",  # Python corrected the model's extraction
    "retried",  # the first extraction failed its checks
    "low_confidence",  # the model said it was unsure of the skill
    "invalid",  # a value breaks the form's rules (type, bounds, choices)
]


class FieldSource(BaseModel):
    path: str  # "amount", "sales/0/amount"
    value: Any
    origin: Origin
    evidence: str | None = None  # the words of the text that give the value
    location: str | None = None  # where in a document ("line 4", "page 2")


class Doubt(BaseModel):
    kind: DoubtKind
    message: str  # in English, for the API; the Playground words each kind itself
    fields: list[str] = Field(default_factory=list)
    numbers: list[float] = Field(default_factory=list)  # "unused": the numbers left over


class ColumnTarget(BaseModel):
    """A value the form takes from a file column: a table column ("employees/name") or a
    list ("values")."""

    path: str
    required: bool = False
    found: str | None = None  # the file column chosen by name, if any


class ColumnChoice(BaseModel):
    """What the person needs to say which file column holds which value, when the headers
    do not name the fields. Python then reads the cells; no model is involved."""

    header: list[str]
    preview: list[list[str]]  # the first rows, as read
    targets: list[ColumnTarget]


class Draft(BaseModel):
    status: Literal["ready", "review", "no_match", "columns"]
    query: str
    lang: str | None = None  # language of the request (fr, de, it, en), when clear
    skill: str | None = None
    operation: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)  # as the skill receives them
    display: dict[str, Any] = Field(default_factory=dict)  # ratios as percentages
    fields: list[FieldSource] = Field(default_factory=list)
    doubts: list[Doubt] = Field(default_factory=list)
    form: Form | None = None
    document: dict[str, Any] | None = None  # name, kind, size, sha256 of a source file
    columns: ColumnChoice | None = None  # status "columns": which file column holds what
    reason: str | None = None
    candidates: list[str] = Field(default_factory=list)
    steps: list[StepTrace] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)


# --------------------------------------------------------------------------- provenance


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def _number_evidence(value: float, mentions: list[normalize.Mention], text: str) -> str | None:
    for m in mentions:
        for candidate in (m.value, m.written):
            if candidate is not None and (
                _close(value, candidate) or _close(value, candidate / 100)
            ):
                return m.text
        if m.kind == "percent" and m.value is not None and _close(value, m.value * 100):
            return m.text
    if any(_close(value, n) or _close(value, n / 100) for n in numbers_in(text)):
        return f"{value:g}"
    if any(_close(value, n) for n in implied_numbers(text)):
        return "frequency stated in words"
    return None


def _date_evidence(value: str, mentions: list[normalize.Mention]) -> str | None:
    try:
        day = dt.date.fromisoformat(value)
    except ValueError:
        return None
    for m in mentions:
        if m.relative:
            continue
        if day in (m.date, m.period_end):
            return m.text
        if (
            m.kind == "number"
            and m.value is not None
            and m.value == day.year
            and (day.month, day.day) == (12, 31)
        ):
            return m.text
    return None


def _text_evidence(value: str, text: str) -> str | None:
    if not value.strip():
        return None
    low = text.lower()
    start = low.find(value.lower())
    if start >= 0:
        return text[start : start + len(value)]
    compact = repair._compact(value)
    if len(compact) >= 5 and compact in repair._compact(text):
        return value
    return None


def _leaves(value: Any, path: str) -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        return [leaf for k, v in value.items() for leaf in _leaves(v, f"{path}/{k}" if path else k)]
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        return [leaf for i, v in enumerate(value) for leaf in _leaves(v, f"{path}/{i}")]
    return [(path, value)]


def _field_at(form: Form, path: str) -> FormField | None:
    parts = [p for p in path.split("/") if not p.isdigit()]
    fields, found = form.fields, None
    for part in parts:
        found = next((f for f in fields if f.name == part), None)
        if found is None:
            return None
        fields = found.fields or []
    return found


def provenance(
    form: Form,
    values: dict[str, Any],
    text: str,
    *,
    lexicon: list[repair.LexiconEntry] | None = None,
    today: dt.date | None = None,
    origin: Origin = "request",
) -> list[FieldSource]:
    """Where each value of `values` comes from, checked against `text`.

    `origin` names the text: "request" for the user's sentence, "document" for a file.
    Fields left out of `values` that have a default are listed with origin "default"."""
    mentions = normalize.find(text, today)
    matches = repair.lexicon_matches(lexicon or [], text)
    out: list[FieldSource] = []
    for path, value in _leaves({k: v for k, v in values.items() if k != "operation"}, ""):
        field = _field_at(form, path)
        default = field.default if field is not None else None
        top = path.split("/")[0]
        evidence: str | None = None
        source: Origin = "model"
        if top in matches and "/" not in path and matches[top][0] == value:
            term = matches[top][1]
            hit = repair._term_pattern(term).search(text)
            source, evidence = "lexicon", hit.group(0) if hit else term
        elif path.split("/")[-1] == EXPRESSION_KEY and isinstance(value, str):
            if not ungrounded_values({EXPRESSION_KEY: value}, text, {}, today):
                source, evidence = origin, "every number of the expression is in the text"
        elif isinstance(value, bool):
            pass
        elif isinstance(value, int | float):
            evidence = _number_evidence(float(value), mentions, text)
        elif isinstance(value, list) and all(
            isinstance(v, int | float) and not isinstance(v, bool) for v in value
        ):
            found = [_number_evidence(float(v), mentions, text) for v in value]
            if value and all(found):
                evidence = ", ".join(str(f) for f in found)
        elif isinstance(value, str):
            if field is not None and field.type == "date":
                evidence = _date_evidence(value, mentions)
            evidence = evidence or _text_evidence(value, text)
        if evidence is not None and source == "model":
            source = origin
        if source == "model" and default is not None and value == default:
            source = "default"
        out.append(FieldSource(path=path, value=value, origin=source, evidence=evidence))
    for f in form.fields:
        if f.name not in values and not f.required:
            out.append(FieldSource(path=f.name, value=f.default, origin="default"))
    return out


# --------------------------------------------------------------------------- drafts


def _form_for(skill: Skill, values: dict[str, Any]) -> Form | None:
    try:
        op = values.get("operation") if isinstance(values, dict) else None
        available = catalog.forms(skill)
        if len(available) == 1:
            return available[0]
        return catalog.form(skill, str(op)) if op is not None else None
    except KeyError:
        return None


def doubts_of(
    form: Form | None,
    values: dict[str, Any],
    fields: list[FieldSource],
    decision: RouteDecision | None = None,
) -> list[Doubt]:
    out: list[Doubt] = []
    if decision is not None and decision.confidence == "low":
        out.append(Doubt(kind="low_confidence", message="The model was unsure of the skill."))
    if form is None:
        out.append(Doubt(kind="missing", message="No operation could be chosen.", fields=[]))
        return out
    missing = [f.name for f in form.fields if f.required and values.get(f.name) in (None, "")]
    if missing:
        out.append(Doubt(kind="missing", message="Required values are not filled.", fields=missing))
    invalid = [
        e
        for e in catalog.field_errors(form.json_schema, values)
        if not (e.validator == "required" and e.path == "")
    ]
    if invalid:
        out.append(
            Doubt(
                kind="invalid",
                message="; ".join(f"{e.path or 'form'}: {e.message}" for e in invalid),
                fields=sorted({e.path for e in invalid if e.path}),
            )
        )
    unsupported = [f.path for f in fields if f.origin == "model"]
    if unsupported:
        out.append(
            Doubt(
                kind="unsupported",
                message="Chosen by the model, with no words of the text to show for it.",
                fields=unsupported,
            )
        )
    defaults = [f.path for f in fields if f.origin == "default"]
    if defaults:
        out.append(Doubt(kind="defaults", message="Left to their default values.", fields=defaults))
    if decision is None:
        return out
    ground = [s for s in decision.steps if s.id == "route_ground"]
    unused = (ground[-1].output_preview or {}).get("unused") if ground else None
    if unused and decision.status == "needs_clarification":
        shown = ", ".join(f"{n:g}" for n in unused)
        out.append(
            Doubt(
                kind="unused",
                message=f"The text also states {shown}, used by no value.",
                numbers=[float(n) for n in unused],
            )
        )
    repaired = [s for s in decision.steps if s.id == "route_repair"]
    if repaired:
        changes = (repaired[-1].output_preview or {}).get("changes", [])
        out.append(
            Doubt(
                kind="repaired",
                message="Python corrected the extraction: " + "; ".join(changes),
                fields=sorted({c.split(":")[0] for c in changes}),
            )
        )
    if any(
        s.id in ("route_extract_repair", "route_extract_other_operation") for s in decision.steps
    ):
        out.append(Doubt(kind="retried", message="The first extraction failed its checks."))
    return out


def draft_from_decision(
    decision: RouteDecision,
    skill: Skill | None,
    *,
    today: dt.date | None = None,
    origin: Origin = "request",
) -> Draft:
    """A draft from a routing decision (whatever its status), with provenance and doubts."""
    base: dict[str, Any] = dict(
        query=decision.query,
        lang=normalize.language_of(decision.query),
        skill=decision.skill,
        reason=decision.reason,
        candidates=decision.candidates,
        steps=decision.steps,
        usage=decision.usage,
    )
    if skill is None or decision.skill is None:
        return Draft(status="no_match", **base)
    values = dict(decision.inputs or {})
    form = _form_for(skill, values)
    fields = (
        provenance(
            form,
            values,
            decision.query,
            lexicon=skill.spec.lexicon_for(decision.query),
            today=today,
            origin=origin,
        )
        if form is not None
        else []
    )
    doubts = doubts_of(form, values, fields, decision)
    return Draft(
        status="review" if doubts else "ready",
        operation=form.operation if form else None,
        values=values,
        display=catalog.to_display(form, values) if form else values,
        fields=fields,
        doubts=doubts,
        form=form,
        **base,
    )


def edits(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Paths whose value the person changed, added or removed."""
    a = dict(_leaves(before, ""))
    b = dict(_leaves(after, ""))
    return sorted(p for p in a.keys() | b.keys() if a.get(p) != b.get(p))
