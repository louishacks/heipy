"""Formulas over named values and dated constants: the computation of community skills.

A community skill (`peritus.community`) declares its inputs, its constants (each value with
the period it is valid for and an official source) and a few formulas written in the
grammar of the exact calculator (`peritus.tools.calc`): numbers, + - * / ^, parentheses,
x%, round/abs/min/max/sqrt and names. Nothing is passed to `eval`; a formula that is not in
that grammar is refused. Each formula may use the inputs, the constants and the formulas
before it. `formula.verify` evaluates the same formulas again with 50-digit decimals.

The constants valid on the reference date (the input named by `date_field`, otherwise
today) are chosen by Python, and every one used becomes a source of the result.
"""

from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, HttpUrl, model_validator

from peritus.errors import ToolError
from peritus.result import Source
from peritus.rules import LenientDate
from peritus.tools.calc import (
    FUNCTIONS,
    MAX_CHARS,
    Node,
    _Decimal,
    _Exact,
    _round_half_up,
    parse,
)
from peritus.tools.registry import ToolRegistry
from peritus.verify import Tolerance, Verification, check, verification

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,40}$")]
Unit = Literal["CHF", "ratio", "number", "days", "months", "years", "hours", "km", "kg"]
MAX_CONSTANTS = 30
MAX_PERIODS = 20
MAX_FORMULAS = 10


class SourceRef(BaseModel):
    """An official source of a constant: the page or text that states the value."""

    url: HttpUrl
    institution: str = Field(min_length=2, max_length=200)
    title: str = Field(min_length=2, max_length=300)
    licence: str | None = Field(default=None, max_length=200)


class ConstantPeriod(BaseModel):
    start: dt.date
    end: dt.date | None = None  # inclusive; None = still in force
    value: float
    source: SourceRef

    @model_validator(mode="after")
    def _ordered(self) -> ConstantPeriod:
        if self.end is not None and self.end < self.start:
            raise ValueError(f"period {self.start} to {self.end} ends before it starts")
        return self


class Constant(BaseModel):
    name: Name
    label: str = Field(min_length=1, max_length=200)
    unit: Unit = "number"
    periods: list[ConstantPeriod] = Field(min_length=1, max_length=MAX_PERIODS)

    @model_validator(mode="after")
    def _no_overlap(self) -> Constant:
        for a, b in zip(self.periods, self.periods[1:], strict=False):
            if a.end is None or b.start <= a.end:
                raise ValueError(
                    f"constant '{self.name}': periods starting {a.start} and {b.start} "
                    "overlap or are not sorted"
                )
        return self

    def at(self, day: dt.date) -> ConstantPeriod:
        for p in self.periods:
            if p.start <= day and (p.end is None or day <= p.end):
                return p
        covered = ", ".join(f"{p.start} to {p.end or '…'}" for p in self.periods)
        raise ToolError(f"No value of '{self.name}' for {day} (covered: {covered}).")


class FormulaSpec(BaseModel):
    name: Name
    label: str = Field(min_length=1, max_length=200)
    expression: str = Field(min_length=1, max_length=MAX_CHARS)
    unit: Unit = "number"
    decimals: int | None = Field(default=None, ge=0, le=6)


class FormulaInput(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict, max_length=50)
    defaults: dict[str, Any] = Field(default_factory=dict, max_length=50)  # for missing values
    constants: list[Constant] = Field(default_factory=list, max_length=MAX_CONSTANTS)
    formulas: list[FormulaSpec] = Field(min_length=1, max_length=MAX_FORMULAS)
    # value of a choice input -> number used in the formulas, per input
    choices: dict[Name, dict[str, float]] = Field(default_factory=dict)
    date_field: Name | None = None  # input holding the reference date (default: today)
    checked_on: LenientDate  # when the constants were last checked against their sources

    @model_validator(mode="after")
    def _names(self) -> FormulaInput:
        seen: set[str] = set()
        for name in [c.name for c in self.constants] + [f.name for f in self.formulas]:
            if name in seen:
                raise ValueError(f"name '{name}' is used twice")
            if name in FUNCTIONS:
                raise ValueError(f"name '{name}' is a function name")
            seen.add(name)
        return self


class RuleUsed(BaseModel):
    name: str
    label: str
    value: float
    unit: str
    valid_from: dt.date
    valid_until: dt.date | None
    source: str


class FormulaLine(BaseModel):
    name: str
    label: str
    value: float
    unit: str


class FormulaResult(BaseModel):
    result: float = Field(description="Value of the first formula.")
    unit: str
    display: str
    headline: str
    results: list[FormulaLine]
    on: dt.date = Field(description="Reference date used to choose the constants.")
    rules: list[RuleUsed]
    exact: bool = Field(description="False when sqrt or a non-integer power was approximated.")
    notes: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)


def names_in(node: Node) -> set[str]:
    """Variable names an expression uses."""
    out = {node.value} if node.kind == "var" else set()
    for arg in node.args:
        out |= names_in(arg)
    return out


def _values(params: FormulaInput) -> dict[str, Any]:
    return params.defaults | {k: v for k, v in params.values.items() if v is not None}


def _reference_date(params: FormulaInput, today: dt.date | None) -> dt.date:
    raw = _values(params).get(params.date_field) if params.date_field else None
    if raw in (None, ""):
        return today or dt.date.today()
    try:
        return dt.date.fromisoformat(str(raw)[:10])
    except ValueError:
        raise ToolError(f"'{params.date_field}' is not a date (YYYY-MM-DD)") from None


def _inputs(params: FormulaInput) -> dict[str, Fraction]:
    out: dict[str, Fraction] = {}
    for name, raw in _values(params).items():
        if name == params.date_field:
            continue
        if name in params.choices:
            if raw not in params.choices[name]:
                allowed = ", ".join(sorted(params.choices[name]))
                raise ToolError(f"'{name}' must be one of: {allowed}")
            out[name] = Fraction(str(params.choices[name][raw]))
        elif isinstance(raw, bool):
            out[name] = Fraction(int(raw))
        elif isinstance(raw, int | float):
            out[name] = Fraction(str(raw))
        elif raw is not None:
            raise ToolError(f"'{name}' must be a number")
    return out


def _source(c: Constant, p: ConstantPeriod, checked_on: dt.date) -> Source:
    end = f" to {p.end}" if p.end else " onwards"
    return Source(
        url=str(p.source.url),
        institution=p.source.institution,
        title=p.source.title,
        retrieved_at=dt.datetime.combine(checked_on, dt.time(), tzinfo=dt.UTC),
        period=f"{p.start}{end}",
        units=c.unit,
        licence=p.source.licence,
    )


def _display(value: Fraction, spec: FormulaSpec) -> str:
    digits = spec.decimals if spec.decimals is not None else 2
    text = f"{_round_half_up(value, digits).__float__():,.{digits}f}".replace(",", "'")
    if spec.unit == "CHF":
        return f"CHF {text}"
    if spec.unit == "ratio":
        return f"{float(value) * 100:.{max(digits - 2, 0)}f} %"
    if spec.unit == "number":
        return text
    return f"{text} {spec.unit}"


def evaluate(params: FormulaInput) -> FormulaResult:
    return evaluate_on(params, None)


def evaluate_on(params: FormulaInput, today: dt.date | None) -> FormulaResult:
    on = _reference_date(params, today)
    variables = _inputs(params)
    rules: list[RuleUsed] = []
    sources: list[Source] = []
    for c in params.constants:
        p = c.at(on)
        variables[c.name] = Fraction(str(p.value))
        rules.append(
            RuleUsed(
                name=c.name,
                label=c.label,
                value=p.value,
                unit=c.unit,
                valid_from=p.start,
                valid_until=p.end,
                source=str(p.source.url),
            )
        )
        source = _source(c, p, params.checked_on)
        if all(s.url != source.url or s.period != source.period for s in sources):
            sources.append(source)

    ev = _Exact(variables)
    lines: list[FormulaLine] = []
    first: tuple[Fraction, FormulaSpec] | None = None
    for f in params.formulas:
        value = ev.ev(parse(f.expression))
        if f.decimals is not None:
            value = _round_half_up(value, f.decimals)
        variables[f.name] = value
        lines.append(FormulaLine(name=f.name, label=f.label, value=float(value), unit=f.unit))
        first = first or (value, f)

    assert first is not None  # at least one formula (schema)
    notes = []
    if on > params.checked_on and params.constants:
        notes.append(
            f"The constants were last checked on {params.checked_on}; "
            "a later change would not be known."
        )
    return FormulaResult(
        result=float(first[0]),
        unit=first[1].unit,
        display=_display(*first),
        headline=first[1].label,
        results=lines,
        on=on,
        rules=rules,
        exact=ev.exact,
        notes=notes,
        sources=sources,
    )


class VerifyInput(BaseModel):
    request: FormulaInput
    computed: FormulaResult


def verify(params: VerifyInput) -> Verification:
    """Evaluate every formula again with 50-digit decimals and the constants of the same
    date, and compare each value."""
    req = params.request
    on = params.computed.on
    with localcontext() as ctx:
        ctx.prec = 50
        variables = {
            k: Decimal(v.numerator) / Decimal(v.denominator) for k, v in _inputs(req).items()
        }
        for c in req.constants:
            variables[c.name] = Decimal(str(c.at(on).value))
        ev = _Decimal(variables)
        checks = []
        for f, line in zip(req.formulas, params.computed.results, strict=True):
            value = ev.ev(parse(f.expression))
            if f.decimals is not None:
                value = value.quantize(Decimal(1).scaleb(-f.decimals), rounding=ROUND_HALF_UP)
            variables[f.name] = value
            checks.append(
                check(f.name, value, line.value, Tolerance(absolute=1e-9, relative=1e-12))
            )
    return verification(checks, "same formulas re-evaluated with 50-digit decimals")


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "formula.evaluate",
        description="Evaluate declared formulas (exact calculator grammar) over the inputs and "
        "the dated, sourced constants valid on the reference date. No code is executed.",
    )(evaluate)
    registry.tool(
        "formula.verify",
        description="Re-evaluate formula.evaluate with 50-digit decimals.",
        kind="validated",
    )(verify)
