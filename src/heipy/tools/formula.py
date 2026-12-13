"""Steps over named values and dated constants: the computation of community skills.

A community skill (`heipy.community`) declares its inputs, its constants (each value with
the period it is valid for and an official source) and a list of steps. Each step has a
`kind`; all of them are data, run by this module, never code:

- `calc`: a formula in the grammar of the exact calculator (`heipy.tools.calc`): numbers,
  + - * / ^, parentheses, x%, round/abs/min/max/sqrt and names. Nothing is passed to `eval`;
- `condition`: "if ... then ... otherwise ...": cases tried in order, each with comparisons
  (`<`, `<=`, `>`, `>=`, `=`, `!=` between formulas, `is` / `is_not` for a choice, a
  canton or a postal code's canton) joined by all/any;
- `brackets`: a dated, sourced scale (tax, fee or premium brackets), progressive (each
  slice at its rate) or by step (the bracket that holds the value sets rate and amount);
- `lookup`: a dated, sourced value per option of a choice, a canton or a postal code;
- `date`: days, months or years between two dates, working days of a canton, or a date
  moved by days, months or working days.

Every step may round (`decimals`, or `round_to` such as 0.05 for 5 centimes). Each step may
use the inputs, the constants and the steps before it. Messages shown under conditions and
a summary sentence (placeholders `{name}` filled by Python) complete the result.

The constants and scales valid on the reference date (the input named by `date_field`,
otherwise today) are chosen by Python, and every one used becomes a source of the result.
`formula.evaluate` computes with exact fractions; `formula.verify` runs every step again
with 50-digit decimals (and dates by a second method) and compares.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from typing import Annotated, Any, Literal, TypeVar

from pydantic import BaseModel, Field, HttpUrl, model_validator

from heipy.errors import ToolError
from heipy.result import Source
from heipy.rules import LenientDate
from heipy.tools.calc import (
    FUNCTIONS,
    MAX_CHARS,
    Node,
    _Decimal,
    _Exact,
    _round_half_up,
    parse,
)
from heipy.tools.registry import ToolRegistry
from heipy.verify import Tolerance, Verification, check, verification

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,40}$")]
Unit = Literal["CHF", "ratio", "number", "days", "months", "years", "hours", "km", "kg", "date"]
Kind = Literal["calc", "condition", "brackets", "lookup", "date"]
Op = Literal["<", "<=", ">", ">=", "=", "!=", "is", "is_not"]
DateOp = Literal[
    "days_between",
    "months_between",
    "years_between",
    "working_days",
    "add_days",
    "add_months",
    "add_working_days",
]
DATE_RESULT_OPS = ("add_days", "add_months", "add_working_days")
KeyKind = Literal["choice", "canton", "postcode"]
MAX_CONSTANTS = 30
MAX_PERIODS = 20
MAX_FORMULAS = 20
MAX_CASES = 10
MAX_ROWS = 30
MAX_MESSAGES = 10
MAX_DAYS = 36600  # a hundred years: the longest span a date step accepts
LANGS = ("fr", "de", "it", "en")


class SourceRef(BaseModel):
    """An official source of a constant: the page or text that states the value."""

    url: HttpUrl
    institution: str = Field(min_length=2, max_length=200)
    title: str = Field(min_length=2, max_length=300)
    licence: str | None = Field(default=None, max_length=200)


class _Period(BaseModel):
    start: dt.date
    end: dt.date | None = None  # inclusive; None = still in force
    source: SourceRef

    @model_validator(mode="after")
    def _ordered(self) -> _Period:
        if self.end is not None and self.end < self.start:
            raise ValueError(f"period {self.start} to {self.end} ends before it starts")
        return self


P = TypeVar("P", bound=_Period)


class ConstantPeriod(_Period):
    value: float


class BracketRow(BaseModel):
    up_to: float | None = None  # inclusive upper bound; None = no limit (last row)
    rate: float = 0.0  # 0.05 = 5 %
    amount: float = 0.0  # fixed amount (step mode)


class BracketPeriod(_Period):
    rows: list[BracketRow] = Field(min_length=1, max_length=MAX_ROWS)

    @model_validator(mode="after")
    def _rows(self) -> BracketPeriod:
        bounds = [r.up_to for r in self.rows]
        if bounds[-1] is not None:
            raise ValueError("the last bracket must have no upper limit")
        if any(b is None for b in bounds[:-1]):
            raise ValueError("only the last bracket may have no upper limit")
        limits = [b for b in bounds[:-1] if b is not None]
        if any(a >= b for a, b in zip(limits, limits[1:], strict=False)):
            raise ValueError("bracket limits must increase")
        return self


class LookupPeriod(_Period):
    values: dict[str, float] = Field(min_length=1, max_length=60)


def _at(periods: list[P], day: dt.date, name: str) -> P:
    for p in periods:
        if p.start <= day and (p.end is None or day <= p.end):
            return p
    covered = ", ".join(f"{p.start} to {p.end or '…'}" for p in periods)
    raise ToolError(f"No value of '{name}' for {day} (covered: {covered}).")


def _no_overlap(periods: list[Any], name: str) -> None:
    for a, b in zip(periods, periods[1:], strict=False):
        if a.end is None or b.start <= a.end:
            raise ValueError(
                f"'{name}': periods starting {a.start} and {b.start} overlap or are not sorted"
            )


class Constant(BaseModel):
    name: Name
    label: str = Field(min_length=1, max_length=200)
    unit: Unit = "number"
    periods: list[ConstantPeriod] = Field(min_length=1, max_length=MAX_PERIODS)

    @model_validator(mode="after")
    def _sorted(self) -> Constant:
        _no_overlap(self.periods, self.name)
        return self

    def at(self, day: dt.date) -> ConstantPeriod:
        return _at(self.periods, day, self.name)


class Comparison(BaseModel):
    left: str = Field(min_length=1, max_length=MAX_CHARS)  # a formula, or a name for is/is_not
    op: Op
    right: str = Field(min_length=1, max_length=MAX_CHARS)  # a formula, or an option value


class Condition(BaseModel):
    when: list[Comparison] = Field(min_length=1, max_length=5)
    match: Literal["all", "any"] = "all"


class Case(Condition):
    then: str = Field(min_length=1, max_length=MAX_CHARS)


class FormulaSpec(BaseModel):
    """One step. `kind` says which fields it uses; `calc` is the default."""

    name: Name
    label: str = Field(min_length=1, max_length=200)
    kind: Kind = "calc"
    unit: Unit = "number"
    decimals: int | None = Field(default=None, ge=0, le=6)
    round_to: float | None = Field(default=None, gt=0, le=1000)  # 0.05: to 5 centimes
    # calc
    expression: str | None = Field(default=None, min_length=1, max_length=MAX_CHARS)
    # condition
    cases: list[Case] = Field(default_factory=list, max_length=MAX_CASES)
    otherwise: str | None = Field(default=None, min_length=1, max_length=MAX_CHARS)
    # brackets
    of: str | None = Field(default=None, min_length=1, max_length=MAX_CHARS)
    mode: Literal["progressive", "step"] = "progressive"
    brackets: list[BracketPeriod] = Field(default_factory=list, max_length=MAX_PERIODS)
    # lookup
    by: Name | None = None
    table: list[LookupPeriod] = Field(default_factory=list, max_length=MAX_PERIODS)
    fallback: float | None = None  # lookup value for an option missing from the table
    # date
    op: DateOp | None = None
    start: Name | None = None
    end: Name | None = None
    amount: str | None = Field(default=None, min_length=1, max_length=MAX_CHARS)
    canton: str | None = Field(default=None, max_length=41)  # input name or a canton code

    @model_validator(mode="after")
    def _fields(self) -> FormulaSpec:
        need: dict[str, list[str]] = {
            "calc": ["expression"],
            "condition": ["cases", "otherwise"],
            "brackets": ["of", "brackets"],
            "lookup": ["by", "table"],
            "date": ["op", "start"],
        }
        missing = [f for f in need[self.kind] if not getattr(self, f)]
        if missing:
            raise ValueError(f"step '{self.name}' ({self.kind}) needs {', '.join(missing)}")
        if self.kind == "brackets":
            _no_overlap(self.brackets, self.name)
        if self.kind == "lookup":
            _no_overlap(self.table, self.name)
        if self.kind == "date":
            assert self.op is not None
            if self.op in DATE_RESULT_OPS:
                if not self.amount:
                    raise ValueError(f"step '{self.name}': {self.op} needs an amount")
                if self.unit != "date":
                    raise ValueError(f"step '{self.name}': {self.op} gives a date (unit: date)")
            else:
                if not self.end:
                    raise ValueError(f"step '{self.name}': {self.op} needs an end date")
                if self.unit == "date":
                    raise ValueError(f"step '{self.name}': {self.op} gives a number, not a date")
            if self.op in ("working_days", "add_working_days") and not self.canton:
                raise ValueError(f"step '{self.name}': working days need a canton")
        elif self.unit == "date":
            raise ValueError(f"step '{self.name}': only a date step gives a date")
        return self

    @property
    def gives_date(self) -> bool:
        return self.kind == "date" and self.op in DATE_RESULT_OPS


class Message(Condition):
    level: Literal["info", "warning"] = "info"
    text: dict[str, str] = Field(min_length=1)  # language -> text


class FormulaInput(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict, max_length=50)
    defaults: dict[str, Any] = Field(default_factory=dict, max_length=50)  # for missing values
    constants: list[Constant] = Field(default_factory=list, max_length=MAX_CONSTANTS)
    formulas: list[FormulaSpec] = Field(min_length=1, max_length=MAX_FORMULAS)
    # value of a choice input -> number used in the formulas, per input
    choices: dict[Name, dict[str, float]] = Field(default_factory=dict)
    # inputs whose text value a condition (is / is_not) or a lookup reads
    keys: dict[Name, KeyKind] = Field(default_factory=dict)
    dates: list[Name] = Field(default_factory=list, max_length=10)  # date inputs
    date_field: Name | None = None  # input holding the reference date (default: today)
    checked_on: LenientDate  # when the constants were last checked against their sources
    messages: list[Message] = Field(default_factory=list, max_length=MAX_MESSAGES)
    summary: dict[str, str] = Field(default_factory=dict)  # language -> sentence with {name}
    main: Name | None = None  # the step shown as the result (default: the first)

    @model_validator(mode="after")
    def _names(self) -> FormulaInput:
        seen: set[str] = set()
        for name in [c.name for c in self.constants] + [f.name for f in self.formulas]:
            if name in seen:
                raise ValueError(f"name '{name}' is used twice")
            if name in FUNCTIONS:
                raise ValueError(f"name '{name}' is a function name")
            seen.add(name)
        if self.main and self.main not in {f.name for f in self.formulas}:
            raise ValueError(f"the main result '{self.main}' is not a step")
        if self.date_field and self.date_field not in self.dates:
            self.dates = [self.date_field, *self.dates]
        return self


class RuleUsed(BaseModel):
    name: str
    label: str
    value: float | None = None  # None for a scale (brackets)
    unit: str
    valid_from: dt.date
    valid_until: dt.date | None
    source: str


class FormulaLine(BaseModel):
    name: str
    label: str
    value: float | None = Field(description="None when the step gives a date.")
    unit: str
    display: str = ""
    date: dt.date | None = None


class Shown(BaseModel):
    level: str
    text: dict[str, str]


class FormulaResult(BaseModel):
    result: float | None = Field(description="Value of the main step (None for a date).")
    unit: str
    display: str
    headline: str
    results: list[FormulaLine]
    on: dt.date = Field(description="Reference date used to choose the constants.")
    rules: list[RuleUsed]
    exact: bool = Field(description="False when sqrt or a non-integer power was approximated.")
    messages: list[Shown] = Field(default_factory=list)
    summary: dict[str, str] = Field(default_factory=dict)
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


def _date(raw: Any, name: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(raw)[:10])
    except ValueError:
        raise ToolError(f"'{name}' is not a date (YYYY-MM-DD)") from None


def _reference_date(params: FormulaInput, today: dt.date | None) -> dt.date:
    raw = _values(params).get(params.date_field) if params.date_field else None
    if raw in (None, ""):
        return today or dt.date.today()
    return _date(raw, str(params.date_field))


def _canton_of_postcode(raw: Any, name: str) -> str:
    from heipy import territory

    try:
        npa = int(raw)
    except (TypeError, ValueError):
        raise ToolError(f"'{name}' must be a Swiss postal code") from None
    places = [p for p in territory.postal_code(npa) if p.canton]
    if not places:
        raise ToolError(f"'{name}': unknown Swiss postal code {npa}")
    return str(places[0].canton)


def _inputs(params: FormulaInput) -> tuple[dict[str, Fraction], dict[str, str], dict[str, dt.date]]:
    """Numbers for the formulas, text keys (choice value, canton) and dates of the inputs."""
    from heipy.territory import CANTONS

    numbers: dict[str, Fraction] = {}
    keys: dict[str, str] = {}
    dates: dict[str, dt.date] = {}
    for name, raw in _values(params).items():
        if name in params.dates:
            if raw not in (None, ""):
                dates[name] = _date(raw, name)
            continue
        kind = params.keys.get(name)
        if name in params.choices:
            if raw not in params.choices[name]:
                allowed = ", ".join(sorted(params.choices[name]))
                raise ToolError(f"'{name}' must be one of: {allowed}")
            numbers[name] = Fraction(str(params.choices[name][raw]))
            keys[name] = str(raw)
        elif kind == "canton":
            code = str(raw).upper()
            if code not in CANTONS:
                raise ToolError(f"'{name}' must be a canton code such as VD or ZH")
            keys[name] = code
        elif kind == "postcode":
            keys[name] = _canton_of_postcode(raw, name)
            numbers[name] = Fraction(int(raw))
        elif isinstance(raw, bool):
            numbers[name] = Fraction(int(raw))
        elif isinstance(raw, int | float):
            numbers[name] = Fraction(str(raw))
        elif raw is not None:
            raise ToolError(f"'{name}' must be a number")
    return numbers, keys, dates


def _source(unit: str, p: _Period, checked_on: dt.date) -> Source:
    end = f" to {p.end}" if p.end else " onwards"
    return Source(
        url=str(p.source.url),
        institution=p.source.institution,
        title=p.source.title,
        retrieved_at=dt.datetime.combine(checked_on, dt.time(), tzinfo=dt.UTC),
        period=f"{p.start}{end}",
        units=unit,
        licence=p.source.licence,
    )


def _display(value: Fraction, unit: str, decimals: int | None) -> str:
    digits = decimals if decimals is not None else 2
    if decimals is None and unit in ("days", "months", "years") and value.denominator == 1:
        digits = 0
    text = f"{float(_round_half_up(value, digits)):,.{digits}f}".replace(",", "'")
    if unit == "CHF":
        return f"CHF {text}"
    if unit == "ratio":
        return f"{float(value) * 100:.{max(digits - 2, 0)}f} %"
    if unit == "number":
        return text
    return f"{text} {unit}"


def add_months(day: dt.date, months: int) -> dt.date:
    """The same day `months` later, the last day of the month when it does not exist."""
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    first_next = dt.date(year + month // 12, month % 12 + 1, 1)
    last = first_next - dt.timedelta(days=1)
    return min(dt.date(year, month, 1) + dt.timedelta(days=day.day - 1), last)


def _months_between(start: dt.date, end: dt.date) -> int:
    """Whole months from start to end: the largest n with add_months(start, n) <= end."""
    if end < start:
        return -_months_between(end, start)
    n = (end.year - start.year) * 12 + end.month - start.month
    while n > 0 and add_months(start, n) > end:
        n -= 1
    return n


def _months_between_by_counting(start: dt.date, end: dt.date) -> int:
    """The same as `_months_between`, counted one month at a time (second method)."""
    if end < start:
        return -_months_between_by_counting(end, start)
    n = 0
    while add_months(start, n + 1) <= end:
        n += 1
    return n


class _Run:
    """One evaluation of the steps: exact fractions (`evaluate`) or 50-digit decimals
    (`verify`). Both share the step logic below; only the arithmetic differs."""

    def __init__(self, params: FormulaInput, on: dt.date, exact: bool) -> None:
        self.params, self.on, self.exact_mode = params, on, exact
        numbers, self.keys, self.dates = _inputs(params)
        self.vars: dict[str, Any] = {k: self.num(v) for k, v in numbers.items()}
        self.exact = True
        self.rules: list[RuleUsed] = []
        self.sources: list[Source] = []
        self.lines: list[FormulaLine] = []
        for c in params.constants:
            p = c.at(on)
            self.vars[c.name] = self.num(p.value)
            self.use(c.name, c.label, c.unit, p, p.value)

    def num(self, x: float | int | Fraction) -> Any:
        if self.exact_mode:
            return x if isinstance(x, Fraction) else Fraction(str(x))
        if isinstance(x, Fraction):
            return Decimal(x.numerator) / Decimal(x.denominator)
        return Decimal(str(x))

    def use(self, name: str, label: str, unit: str, p: _Period, value: float | None) -> None:
        self.rules.append(
            RuleUsed(
                name=name,
                label=label,
                value=value,
                unit=unit,
                valid_from=p.start,
                valid_until=p.end,
                source=str(p.source.url),
            )
        )
        source = _source(unit, p, self.params.checked_on)
        if all(s.url != source.url or s.period != source.period for s in self.sources):
            self.sources.append(source)

    def expr(self, text: str) -> Any:
        if self.exact_mode:
            ev = _Exact(self.vars)
            value = ev.ev(parse(text))
            self.exact = self.exact and ev.exact
            return value
        return _Decimal(self.vars).ev(parse(text))

    def round(self, value: Any, f: FormulaSpec) -> Any:
        if f.round_to is not None:
            step = self.num(f.round_to)
            if self.exact_mode:
                value = _round_half_up(value / step, 0) * step
            else:
                value = (value / step).quantize(Decimal(1), rounding=ROUND_HALF_UP) * step
        if f.decimals is not None:
            if self.exact_mode:
                value = _round_half_up(value, f.decimals)
            else:
                value = value.quantize(Decimal(1).scaleb(-f.decimals), rounding=ROUND_HALF_UP)
        return value

    def holds(self, cond: Condition) -> bool:
        results = [self.compare(c) for c in cond.when]
        return all(results) if cond.match == "all" else any(results)

    def compare(self, c: Comparison) -> bool:
        if c.op in ("is", "is_not"):
            if c.left not in self.keys:
                raise ToolError(f"'{c.left}' has no value to compare (a choice or a canton)")
            same = self.keys[c.left] == c.right
            return same if c.op == "is" else not same
        a, b = self.expr(c.left), self.expr(c.right)
        ops: dict[str, Callable[[Any, Any], bool]] = {
            "<": lambda x, y: x < y,
            "<=": lambda x, y: x <= y,
            ">": lambda x, y: x > y,
            ">=": lambda x, y: x >= y,
            "=": lambda x, y: x == y,
            "!=": lambda x, y: x != y,
        }
        return ops[c.op](a, b)

    def brackets(self, f: FormulaSpec) -> Any:
        assert f.of is not None
        x = self.expr(f.of)
        p = _at(f.brackets, self.on, f.name)
        self.use(f.name, f.label, f.unit, p, None)
        zero = self.num(0)
        if f.mode == "progressive":
            total, lower = zero, zero
            for row in p.rows:
                upper = None if row.up_to is None else self.num(row.up_to)
                top = x if upper is None else min(x, upper)
                if top > lower:
                    total += (top - lower) * self.num(row.rate)
                if upper is None or x <= upper:
                    break
                lower = upper
            return total
        for row in p.rows:
            if row.up_to is None or x <= self.num(row.up_to):
                return self.num(row.amount) + self.num(row.rate) * x
        raise AssertionError("the last bracket has no limit")  # pragma: no cover

    def lookup(self, f: FormulaSpec) -> Any:
        assert f.by is not None
        if f.by not in self.keys:
            raise ToolError(f"'{f.by}' has no value to look up (a choice, canton or postal code)")
        key = self.keys[f.by]
        p = _at(f.table, self.on, f.name)
        value = p.values.get(key, f.fallback)
        if value is None:
            raise ToolError(f"'{f.name}': no value for '{key}'")
        self.use(f.name, f"{f.label} ({key})", f.unit, p, value)
        return self.num(value)

    def date_of(self, name: str | None) -> dt.date:
        if name is None or name not in self.dates:
            raise ToolError(f"'{name}' is not a date that was given or computed")
        return self.dates[name]

    def canton_of(self, f: FormulaSpec) -> str:
        assert f.canton is not None
        return self.keys.get(f.canton, f.canton.upper())

    def whole(self, value: Any, what: str) -> int:
        number = Fraction(value) if not self.exact_mode else value
        if number.denominator != 1:
            raise ToolError(f"{what} must be a whole number")
        if abs(number.numerator) > MAX_DAYS:
            raise ToolError(f"{what} is too large")
        return int(number.numerator)

    def date_step(self, f: FormulaSpec) -> Any:
        try:
            return self._date_step(f)
        except (OverflowError, ValueError) as exc:
            raise ToolError(f"'{f.name}': the date is out of range ({exc})") from None

    def _date_step(self, f: FormulaSpec) -> Any:
        from heipy.tools.workdays import add_working_days, count_working_days

        start = self.date_of(f.start)
        if f.op in DATE_RESULT_OPS:
            assert f.amount is not None
            n = self.whole(self.expr(f.amount), f"'{f.name}' amount")
            if f.op == "add_days":
                return start + dt.timedelta(days=n)
            if f.op == "add_months":
                return add_months(start, n)
            return add_working_days(start, n, self.canton_of(f))
        end = self.date_of(f.end)
        if abs((end - start).days) > MAX_DAYS:
            raise ToolError(f"'{f.name}': the dates are too far apart")
        if f.op == "days_between":
            days = (end - start).days if self.exact_mode else end.toordinal() - start.toordinal()
            return self.num(days)
        if f.op == "working_days":
            if end < start:
                return self.num(-count_working_days(end, start, self.canton_of(f)))
            return self.num(count_working_days(start, end, self.canton_of(f)))
        months = (
            _months_between(start, end)
            if self.exact_mode
            else _months_between_by_counting(start, end)
        )
        if f.op == "months_between":
            return self.num(months)
        return self.num(int(months / 12))  # whole years, toward zero

    def step(self, f: FormulaSpec) -> Any:
        if f.kind == "calc":
            assert f.expression is not None
            return self.expr(f.expression)
        if f.kind == "condition":
            for case in f.cases:
                if self.holds(case):
                    return self.expr(case.then)
            assert f.otherwise is not None
            return self.expr(f.otherwise)
        if f.kind == "brackets":
            return self.brackets(f)
        if f.kind == "lookup":
            return self.lookup(f)
        return self.date_step(f)

    def run(self) -> list[Any]:
        out = []
        for f in self.params.formulas:
            value = self.step(f)
            if isinstance(value, dt.date):
                self.dates[f.name] = value
                out.append(value)
                continue
            value = self.round(value, f)
            self.vars[f.name] = value
            out.append(value)
        return out


def _fill(template: str, shown: dict[str, str]) -> str:
    out = template
    for name, text in shown.items():
        out = out.replace("{" + name + "}", text)
    return out


def evaluate(params: FormulaInput) -> FormulaResult:
    return evaluate_on(params, None)


def evaluate_on(params: FormulaInput, today: dt.date | None) -> FormulaResult:
    on = _reference_date(params, today)
    run = _Run(params, on, exact=True)
    values = run.run()
    lines: list[FormulaLine] = []
    shown: dict[str, str] = {}
    for f, value in zip(params.formulas, values, strict=True):
        if isinstance(value, dt.date):
            line = FormulaLine(
                name=f.name,
                label=f.label,
                value=None,
                unit="date",
                display=value.isoformat(),
                date=value,
            )
        else:
            line = FormulaLine(
                name=f.name,
                label=f.label,
                value=float(value),
                unit=f.unit,
                display=_display(value, f.unit, f.decimals),
            )
        lines.append(line)
        shown[f.name] = line.display
    for name, raw in _values(params).items():
        shown.setdefault(name, str(raw))
    messages = [Shown(level=m.level, text=dict(m.text)) for m in params.messages if run.holds(m)]
    summary = {lang: _fill(text, shown) for lang, text in params.summary.items()}

    notes = []
    if on > params.checked_on and run.rules:
        notes.append(
            f"The constants were last checked on {params.checked_on}; "
            "a later change would not be known."
        )
    first = next((line for line in lines if line.name == params.main), lines[0])
    return FormulaResult(
        result=first.value,
        unit=first.unit,
        display=first.display,
        headline=first.label,
        results=lines,
        on=on,
        rules=run.rules,
        exact=run.exact,
        messages=messages,
        summary=summary,
        notes=notes,
        sources=run.sources,
    )


class VerifyInput(BaseModel):
    request: FormulaInput
    computed: FormulaResult


def verify(params: VerifyInput) -> Verification:
    """Run every step again with 50-digit decimals (dates by a second method) and the
    constants of the same date, and compare each value."""
    with localcontext() as ctx:
        ctx.prec = 50
        values = _Run(params.request, params.computed.on, exact=False).run()
    checks = []
    conditions: dict[str, bool] = {}
    for f, line, value in zip(
        params.request.formulas, params.computed.results, values, strict=True
    ):
        if isinstance(value, dt.date):
            conditions[f.name] = line.date == value
        elif line.value is None:
            conditions[f.name] = False
        else:
            checks.append(
                check(f.name, value, line.value, Tolerance(absolute=1e-9, relative=1e-12))
            )
    return verification(checks, "same steps re-run with 50-digit decimals", conditions=conditions)


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "formula.evaluate",
        description="Run declared steps (formulas, conditions, brackets, lookups, dates) over "
        "the inputs and the dated, sourced constants valid on the reference date. No code "
        "is executed.",
    )(evaluate)
    registry.tool(
        "formula.verify",
        description="Re-run formula.evaluate with 50-digit decimals.",
        kind="validated",
    )(verify)
