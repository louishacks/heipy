"""Small-company calculations with Swiss rules.

- Late interest: CO art. 104 al. 1 (5 % a year; a higher contractual rate, al. 2, may be
  given). Days counted actual/365 by default, or 30/360 (commercial convention) on request.
  Default starts on the day after a fixed due date (CO 102 al. 2) or after the reminder.
- Audit: CO art. 727 al. 1 ch. 2 (ordinary audit when two of balance sheet total
  CHF 20 m, revenue CHF 40 m, 250 full-time jobs are exceeded in two successive years),
  727a al. 2 (opting out of the limited audit with at most 10 full-time jobs).
- Depreciation: ESTV notice A 1995 "Abschreibungen auf dem Anlagevermögen geschäftlicher
  Betriebe" (normal rates on book value; half the rate on the acquisition cost).
- Break-even: fixed costs / (price - variable cost); no rule of law involved.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.rules import LenientDate, fedlex
from peritus.tools.money import cents, display
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO
from peritus.verify import EXACT, HALF_CENTIME, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 7)
Amount = Annotated[float, Field(ge=0, le=1e12)]
CO = fedlex(
    "27/317_321_377",
    "SR 220",
    "CO art. 102 and 104 (default and 5 % late interest), 727 and 727a (audit)",
    CHECKED_ON,
)
ESTV_A1995 = Source(
    url="https://www.sz.ch/public/upload/assets/58667/"
    "Merkblatt%20A_1995%20Gesch%C3%A4ftliche%20Betriebe.pdf",
    institution="Federal Tax Administration (ESTV), copy published by the canton of Schwyz",
    title="Merkblatt A 1995: Abschreibungen auf dem Anlagevermögen geschäftlicher Betriebe "
    "(normal rates for the direct federal tax)",
    retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
)


def _money(x: Fraction) -> float:
    return float(cents(Decimal(x.numerator) / Decimal(x.denominator))) if x else 0.0


# --------------------------------------------------------------------------- late interest


class InterestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Annotated[float, Field(gt=0, le=1e12)] = Field(description="Unpaid amount.")
    start: LenientDate = Field(description="First day of default (day after the due date).")
    end: LenientDate = Field(description="Day of payment or of the calculation.")
    rate: Annotated[float, Field(ge=0, le=0.5, json_schema_extra=RATIO)] = Field(
        default=0.05, description="Yearly rate: 5 % by law, higher only if agreed."
    )
    day_count: Literal["act/365", "30/360"] = "act/365"

    @model_validator(mode="after")
    def _order(self) -> InterestRequest:
        if self.end < self.start:
            raise ValueError("end before start")
        return self


class InterestResult(BaseModel):
    days: int
    interest: float
    total: float
    result: float
    display: str
    assumptions: list[str]
    sources: list[Source]


def days_30_360(start: dt.date, end: dt.date) -> int:
    """Days from start to end, both included, with 30-day months."""
    d1, d2 = min(start.day, 30), min(end.day, 30)
    return (end.year - start.year) * 360 + (end.month - start.month) * 30 + (d2 - d1) + 1


def days_months(start: dt.date, end: dt.date) -> int:
    """Days from start to end, both included, counting every month as 30 days: an end on
    the last day of its month (28 February too) closes a whole month. Used for accruals and
    depreciation pro rata, where a period of whole months must give whole months."""
    last = (end + dt.timedelta(days=1)).day == 1
    d1, d2 = min(start.day, 30), 30 if last else min(end.day, 30)
    return (end.year - start.year) * 360 + (end.month - start.month) * 30 + (d2 - d1) + 1


def interest_days(req: InterestRequest) -> tuple[int, int]:
    if req.day_count == "30/360":
        return days_30_360(req.start, req.end), 360
    return (req.end - req.start).days + 1, 365


def late_interest(params: InterestRequest) -> InterestResult:
    days, basis = interest_days(params)
    interest = exact(params.amount) * exact(params.rate) * days / basis
    notes = [
        f"{params.rate * 100:g} % a year from {params.start} to {params.end}, both days "
        f"included, {params.day_count}.",
        "Late interest is owed from the default: the day after a due date agreed or fixed "
        "(CO 102 al. 2), otherwise after a reminder (CO 102 al. 1).",
        "No interest on interest; partial payments are not taken into account.",
    ]
    if params.rate > 0.05:
        notes.append(
            "A rate above 5 % is owed only if the contract provides for it (CO 104 al. 2)."
        )
    elif params.rate < 0.05:
        notes.append(
            "The law gives 5 % even if a lower contractual rate was agreed (CO 104 al. 1)."
        )
    return InterestResult(
        days=days,
        interest=_money(interest),
        total=_money(exact(params.amount) + interest),
        result=_money(interest),
        display=f"Late interest {display(_money(interest))} for {days} days",
        assumptions=notes,
        sources=[CO],
    )


class InterestVerifyInput(BaseModel):
    request: InterestRequest
    computed: InterestResult


def verify_interest(params: InterestVerifyInput) -> Verification:
    """Days counted again by walking the calendar (actual) or by months (30/360)."""
    r, c = params.request, params.computed
    if r.day_count == "act/365":
        days = len(range(r.start.toordinal(), r.end.toordinal() + 1))
        basis = 365
    else:
        months = (r.end.year * 12 + r.end.month) - (r.start.year * 12 + r.start.month)
        days = months * 30 - min(r.start.day, 30) + min(r.end.day, 30) + 1
        basis = 360
    interest = Fraction(Decimal(str(r.amount))) * Fraction(Decimal(str(r.rate))) * days / basis
    return verification(
        [
            check("days", days, c.days, EXACT),
            check("interest", interest, c.interest, HALF_CENTIME),
        ],
        "days recounted on the calendar, interest recomputed from decimal strings",
    )


# --------------------------------------------------------------------------- audit


class YearFigures(BaseModel):
    model_config = ConfigDict(extra="forbid")
    balance_sheet_total: Amount
    revenue: Amount
    full_time_jobs: Annotated[float, Field(ge=0, le=1e6)] = Field(
        description="Full-time jobs, yearly average."
    )


class AuditRequest(BaseModel):
    """The last two financial years of a company (AG, GmbH, cooperative)."""

    model_config = ConfigDict(extra="forbid")
    previous_year: YearFigures
    last_year: YearFigures
    listed_or_bonds: bool = Field(default=False, description="Listed shares or bond debt.")
    consolidates: bool = Field(default=False, description="Must prepare group accounts.")


class AuditResult(BaseModel):
    audit: Literal["ordinary", "limited", "limited, opting out possible"]
    thresholds_exceeded_previous: int
    thresholds_exceeded_last: int
    result: int = Field(description="1 ordinary, 2 limited, 3 opting out possible.")
    display: str
    assumptions: list[str]
    sources: list[Source]


LIMITS = (20_000_000, 40_000_000, 250)


def exceeded(y: YearFigures) -> int:
    figures = (y.balance_sheet_total, y.revenue, y.full_time_jobs)
    return sum(1 for value, limit in zip(figures, LIMITS, strict=True) if value > limit)


def audit(params: AuditRequest) -> AuditResult:
    before, last = exceeded(params.previous_year), exceeded(params.last_year)
    notes = [
        "CO 727: ordinary audit when two of CHF 20 m balance sheet total, CHF 40 m revenue "
        "and 250 full-time jobs are exceeded in two successive years, or for listed "
        "companies, bond debtors and groups.",
        "CO 727a al. 2: with at most 10 full-time jobs on yearly average, all shareholders "
        "may agree to opt out of the limited audit; it is entered in the commercial "
        "register before the financial year starts.",
        "Sole proprietorships and partnerships are not audited; an ordinary audit may also "
        "be asked by shareholders holding 10 % of the capital (CO 727 al. 2).",
    ]
    if params.listed_or_bonds or params.consolidates or (before >= 2 and last >= 2):
        kind: Literal["ordinary", "limited", "limited, opting out possible"] = "ordinary"
        code = 1
    elif params.last_year.full_time_jobs <= 10:
        kind, code = "limited, opting out possible", 3
    else:
        kind, code = "limited", 2
    return AuditResult(
        audit=kind,
        thresholds_exceeded_previous=before,
        thresholds_exceeded_last=last,
        result=code,
        display=f"Audit: {kind}",
        assumptions=notes,
        sources=[CO],
    )


class AuditVerifyInput(BaseModel):
    request: AuditRequest
    computed: AuditResult


def verify_audit(params: AuditVerifyInput) -> Verification:
    r, c = params.request, params.computed

    def count(y: YearFigures) -> int:
        n = 0
        n += y.balance_sheet_total > 20e6
        n += y.revenue > 40e6
        n += y.full_time_jobs > 250
        return n

    ordinary = (
        r.listed_or_bonds or r.consolidates or min(count(r.previous_year), count(r.last_year)) >= 2
    )
    code = 1 if ordinary else 3 if r.last_year.full_time_jobs <= 10 else 2
    return verification(
        [
            check("thresholds_exceeded_previous", count(r.previous_year), c.thresholds_exceeded_previous, EXACT),
            check("thresholds_exceeded_last", count(r.last_year), c.thresholds_exceeded_last, EXACT),
            check("result", code, c.result, EXACT),
        ],
        "thresholds counted again with the limits written out",
    )  # fmt: skip


# --------------------------------------------------------------------------- depreciation

Category = Literal[
    "residential_building", "residential_building_with_land",
    "office_building", "office_building_with_land",
    "hotel_building", "hotel_building_with_land",
    "industrial_building", "industrial_building_with_land",
    "high_bay_warehouse", "building_on_third_party_land", "rail_siding", "water_pipes",
    "tanks_containers", "furniture_fixtures", "transport_without_motor",
    "production_machines", "motor_vehicles", "shift_machines", "chemical_machines",
    "office_machines", "it_hardware_software", "control_systems", "safety_measuring",
    "tools_equipment", "hotel_tableware_linen", "intangible_goodwill",
]  # fmt: skip

# ESTV notice A 1995, section 1: normal rates in % of the book value.
ESTV_RATES: dict[str, str] = {
    "residential_building": "2", "residential_building_with_land": "1.5",
    "office_building": "4", "office_building_with_land": "3",
    "hotel_building": "6", "hotel_building_with_land": "4",
    "industrial_building": "8", "industrial_building_with_land": "7",
    "high_bay_warehouse": "15", "building_on_third_party_land": "20", "rail_siding": "20",
    "water_pipes": "20", "tanks_containers": "20", "furniture_fixtures": "25",
    "transport_without_motor": "30", "production_machines": "30", "motor_vehicles": "40",
    "shift_machines": "40", "chemical_machines": "40", "office_machines": "40",
    "it_hardware_software": "40", "control_systems": "40", "safety_measuring": "40",
    "tools_equipment": "45", "hotel_tableware_linen": "45", "intangible_goodwill": "40",
}  # fmt: skip


def estv_rate(category: str) -> Fraction:
    return Fraction(ESTV_RATES[category]) / 100


class DepreciationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cost: Annotated[float, Field(gt=0, le=1e12)] = Field(description="Acquisition cost.")
    category: Category | None = Field(
        default=None, description="ESTV category; gives the normal rate."
    )
    rate: Annotated[float, Field(gt=0, le=1, json_schema_extra=RATIO)] | None = Field(
        default=None, description="Rate on the book value, instead of the ESTV rate."
    )
    useful_life: Annotated[int, Field(ge=1, le=100)] | None = Field(
        default=None,
        description="Useful life in years: straight-line, the same share of the cost each year.",
    )
    method: Literal["declining", "straight_line"] = Field(
        default="declining",
        description="On the book value (declining) or on the cost at half the rate.",
    )
    years: Annotated[int, Field(ge=1, le=50)] = 5
    acquired: LenientDate | None = Field(
        default=None,
        description="Day the asset was acquired or put in use: the first year is pro rata.",
    )
    year_end: LenientDate | None = Field(
        default=None,
        description="Closing date of the first financial year (default 31 December of the "
        "year of acquisition).",
    )
    year: Annotated[int, Field(ge=1900, le=2200)] | None = Field(
        default=None,
        description="Financial year asked for (calendar year of its closing date).",
    )

    @model_validator(mode="after")
    def _one_rate(self) -> DepreciationRequest:
        if self.category is None and self.rate is None and self.useful_life is None:
            raise ValueError("give one of category, rate or useful_life")
        # The person's own figure wins over the ESTV category's normal rate ("machine,
        # 30 % declining"): a useful life first, then a rate.
        if self.useful_life is not None:
            self.category, self.rate = None, None
        elif self.rate is not None:
            self.category = None
        if self.useful_life is not None:
            self.method = "straight_line"
        if self.year is not None and self.acquired is None:
            raise ValueError("a financial year needs the acquisition date")
        return self


class DepreciationYear(BaseModel):
    year: int
    depreciation: float
    book_value: float
    fiscal_year: int | None = Field(default=None, description="Calendar year of the closing date.")


class DepreciationResult(BaseModel):
    rate: float = Field(json_schema_extra=RATIO)
    method: str
    first_year_share: float = Field(
        default=1.0, description="Share of a full year in the first year (pro rata, 30/360)."
    )
    schedule: list[DepreciationYear]
    total_depreciation: float
    book_value_end: float
    result: float = Field(description="Depreciation of the year asked, or of the first year.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _rate(req: DepreciationRequest) -> Fraction:
    if req.useful_life is not None:
        return Fraction(1, req.useful_life)
    base = exact(req.rate) if req.rate is not None else estv_rate(str(req.category))
    return base / 2 if req.method == "straight_line" else base


def _first_close(req: DepreciationRequest) -> dt.date | None:
    if req.acquired is None:
        return None
    if req.year_end is not None:
        if req.year_end < req.acquired:
            raise ToolError("The first closing date is before the acquisition date")
        if (req.year_end - req.acquired).days > 731:
            raise ToolError("The first closing date is more than two years after the acquisition")
        return req.year_end
    return dt.date(req.acquired.year, 12, 31)


def _share(req: DepreciationRequest) -> Fraction:
    close = _first_close(req)
    if close is None or req.acquired is None:
        return Fraction(1)
    return Fraction(days_months(req.acquired, close), 360)


def depreciation(params: DepreciationRequest) -> DepreciationResult:
    rate, cost, share = _rate(params), exact(params.cost), _share(params)
    close = _first_close(params)
    years = params.years
    if params.useful_life is not None:
        years = max(years, params.useful_life + (1 if share < 1 else 0))
    if params.year is not None and close is not None:
        if params.year < close.year:
            raise ToolError(f"The asset was acquired after the financial year {params.year}")
        years = max(years, params.year - close.year + 1)
        if years > 50:
            raise ToolError("At most 50 years")
    value, rows = cost, []
    for i in range(years):
        part = share if i == 0 else Fraction(1)
        amount = cost * rate * part if params.method == "straight_line" else value * rate * part
        amount = min(amount, value)
        value -= amount
        rows.append(
            DepreciationYear(
                year=i + 1,
                depreciation=_money(amount),
                book_value=_money(value),
                fiscal_year=close.year + i if close is not None else None,
            )
        )
    if params.useful_life is not None:
        how = f"Straight-line over a useful life of {params.useful_life} years."
    elif params.method == "straight_line":
        how = "Straight-line: half the rate on the acquisition cost (ESTV note 3)."
    else:
        how = "Declining: the rate on the book value of each year."
    notes = [
        "ESTV notice A 1995 normal rates apply to the direct federal tax; cantons mostly "
        "follow them. Higher depreciation must be justified."
        if params.category
        else "Rate given by the person, not an ESTV normal rate.",
        how,
    ]
    if close is None:
        notes.append("Full years only: no pro rata for an asset bought during the year.")
    else:
        notes.append(
            f"First year pro rata from {params.acquired} to {close}: "
            f"{float(share) * 100:.2f} % of a year (30/360)."
        )
    if params.category and params.category.endswith("_with_land"):
        notes.append("Buildings with land in one item: depreciation only down to the value "
                     "of the land (ESTV note 5); the land value is not checked here.")  # fmt: skip
    asked = rows[0]
    if params.year is not None:
        asked = next(r for r in rows if r.fiscal_year == params.year)
    label = f"in {asked.fiscal_year}" if asked.fiscal_year else "the first year"
    return DepreciationResult(
        rate=float(rate),
        method=params.method,
        first_year_share=float(share),
        schedule=rows,
        total_depreciation=_money(cost - value),
        book_value_end=_money(value),
        result=asked.depreciation,
        display=f"{float(rate) * 100:g} % {params.method.replace('_', '-')}: "
        f"{display(asked.depreciation)} {label}, book value {display(_money(value))} after "
        f"{years} years",
        assumptions=notes,
        sources=[ESTV_A1995] if params.category else [],
    )


class DepreciationVerifyInput(BaseModel):
    request: DepreciationRequest
    computed: DepreciationResult


def verify_depreciation(params: DepreciationVerifyInput) -> Verification:
    """Closed forms: cost x (1 - r f)(1 - r)^(n-1) (declining, first year share f) or
    cost x max(0, 1 - r (f + n - 1)) (straight-line)."""
    r, c = params.request, params.computed
    rate, cost, n = _rate(r), exact(r.cost), len(c.schedule)
    f = (
        Fraction(days_months(r.acquired, _first_close(r) or r.acquired), 360)
        if r.acquired
        else Fraction(1)
    )
    if r.method == "declining":
        end = cost * (1 - rate * f) * (1 - rate) ** (n - 1)
    else:
        end = cost * max(Fraction(0), 1 - rate * (f + n - 1))
    return verification(
        [
            check("book_value_end", end, c.book_value_end, HALF_CENTIME),
            check("total_depreciation", cost - end, c.total_depreciation, HALF_CENTIME),
        ],
        "closed-form book value after n years",
    )  # fmt: skip


# --------------------------------------------------------------------------- break-even


class BreakEvenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fixed_costs: Amount = Field(description="Fixed costs of the period.")
    price: Annotated[float, Field(gt=0, le=1e9)] = Field(description="Selling price per unit.")
    variable_cost: Amount = Field(description="Variable cost per unit.")
    target_profit: Amount = Field(default=0, description="Profit wanted for the period.")
    expected_units: Annotated[float, Field(ge=0, le=1e12)] | None = None


class BreakEvenResult(BaseModel):
    contribution_margin: float
    contribution_margin_ratio: float = Field(json_schema_extra=RATIO)
    break_even_units: float
    break_even_units_rounded_up: int
    break_even_revenue: float
    safety_margin: float | None = Field(default=None, json_schema_extra=RATIO)
    profit_at_expected: float | None = None
    result: float
    display: str
    assumptions: list[str]


def break_even(params: BreakEvenRequest) -> BreakEvenResult:
    p, v = exact(params.price), exact(params.variable_cost)
    margin = p - v
    if margin <= 0:
        raise ToolError("The price must exceed the variable cost per unit.")
    units = (exact(params.fixed_costs) + exact(params.target_profit)) / margin
    rounded = -(-units.numerator // units.denominator)
    safety = profit = None
    if params.expected_units is not None:
        q = exact(params.expected_units)
        profit = _money(q * margin - exact(params.fixed_costs))
        safety = float((q - units) / q) if q else None
    return BreakEvenResult(
        contribution_margin=_money(margin),
        contribution_margin_ratio=float(margin / p),
        break_even_units=float(units),
        break_even_units_rounded_up=rounded,
        break_even_revenue=_money(units * p),
        safety_margin=safety,
        profit_at_expected=profit,
        result=float(units),
        display=f"{rounded} units, revenue {display(_money(units * p))}",
        assumptions=[
            "Constant price and variable cost per unit; fixed costs do not change with volume.",
            "Units are rounded up: a fraction of a unit cannot be sold."
            if not params.target_profit
            else "Includes the target profit given.",
        ],
    )


class BreakEvenVerifyInput(BaseModel):
    request: BreakEvenRequest
    computed: BreakEvenResult


def verify_break_even(params: BreakEvenVerifyInput) -> Verification:
    """Revenue route: (fixed + profit) / margin ratio, then units = revenue / price."""
    r, c = params.request, params.computed
    ratio = 1 - exact(r.variable_cost) / exact(r.price)
    revenue = (exact(r.fixed_costs) + exact(r.target_profit)) / ratio
    return verification(
        [
            check("break_even_revenue", revenue, c.break_even_revenue, HALF_CENTIME),
            check("break_even_units", revenue / exact(r.price), c.break_even_units, EXACT),
        ],
        "break-even revenue through the contribution margin ratio",
    )


# --------------------------------------------------------------------------- registration


def register(registry: ToolRegistry) -> None:
    tool = registry.tool
    tool("business.late_interest", description="Late interest (CO 104) on an unpaid amount.")(
        late_interest
    )
    tool("business.audit", description="Audit requirement of a company (CO 727, 727a).")(audit)
    tool("business.depreciation", description="Depreciation schedule with ESTV normal rates.")(
        depreciation
    )
    tool("business.break_even", description="Break-even units and revenue.")(break_even)
    v = ValueKind.VALIDATED
    tool("business.verify_late_interest", description="Recompute late interest.", kind=v)(
        verify_interest
    )
    tool("business.verify_audit", description="Recount audit thresholds.", kind=v)(verify_audit)
    tool("business.verify_depreciation", description="Recompute a schedule.", kind=v)(
        verify_depreciation
    )
    tool("business.verify_break_even", description="Recompute a break-even.", kind=v)(
        verify_break_even
    )
