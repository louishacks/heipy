"""Swiss old-age pension estimate: AHV/AVS (1st pillar) and the BVG/LPP legal minimum
(2nd pillar), plus the reference age.

An estimate, not a pension statement: the AHV uses the person's average income (the real
"revenu annuel moyen déterminant" revalues past incomes and adds education and care
credits) and the BVG projects the legal minimum with a constant salary. Exact figures come
from the AHV compensation office (extract of the individual account) and the pension fund.

Rules:
- LAVS art. 34: monthly full pension = 74/100 x minimum + 13/600 x average income up to
  36 x the minimum; above, 104/100 x minimum + 8/600 x average income; at least the
  minimum (income up to 12 x), at most twice the minimum (from 72 x).
- Partial pension (missing years): approximated as full pension x years / 44 (the official
  scales 1-43 are rounded ratios close to it).
- LAVS art. 34ter: a 13th pension in December, 1/12 of the year's pensions (from 2026).
- LAVS art. 21 and AVS 21 transitional provisions: reference age 65; women born 1961, 1962
  and 1963: 64 years and 3, 6 and 9 months; women born 1960 or earlier: 64.
- LPP art. 15-16 and OPP 2 art. 12: age credits on the coordinated salary, minimum interest;
  LPP art. 14: conversion rate 6.8 %.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.rules import Period, RuleTable, fedlex
from peritus.tools import payroll
from peritus.tools.money import cents, dec, display, money
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO
from peritus.verify import Tolerance, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 7)
FULL_YEARS = 44
CONVERSION_RATE = Decimal("0.068")


def _src(url: str, title: str, institution: str) -> Source:
    return Source(
        url=url,
        institution=institution,
        title=title,
        retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
    )


LAVS = fedlex(
    "63/837_843_843",
    "SR 831.10",
    "LAVS art. 21 (reference age), 34 (pension formula), 34ter (13th pension)",
    CHECKED_ON,
)
LPP = fedlex(
    "1983/797_797_797",
    "SR 831.40",
    "LPP art. 14 (conversion rate 6.8 %), 15-16 (minimum interest, age credits)",
    CHECKED_ON,
)
PENSIONS_2027 = _src(
    "https://www.admin.ch/fr/newnsb/BqB41FVYi5FB",
    "Press release 2026-10-02: minimum AHV pension 1,280 a month from 2027-01-01",
    "Federal Council",
)
INTEREST_2027 = _src(
    "https://www.admin.ch/fr/newnsb/8DF8zxcfvu7l",
    "Press release 2026-11-04: BVG minimum interest rate 2 % from 2027-01-01",
    "Federal Council",
)
INTEREST_2024 = _src(
    "https://www.admin.ch/fr/newnsb/8QdyDi9kz0trzgbwDud08",
    "BVG minimum interest rate 1.25 % (2024 to 2026)",
    "Federal Council",
)


class _Year(BaseModel):
    min_pension: Decimal  # monthly full pension
    bvg_interest: Decimal


PARAMETERS = RuleTable(
    "Swiss pension parameters",
    checked_on=CHECKED_ON,
    periods=[
        Period(
            dt.date(2025, 1, 1),
            dt.date(2026, 12, 31),
            _Year(min_pension=Decimal(1260), bvg_interest=Decimal("0.0125")),
            [LAVS, LPP, INTEREST_2024],
        ),
        Period(
            dt.date(2027, 1, 1),
            dt.date(2027, 12, 31),
            _Year(min_pension=Decimal(1280), bvg_interest=Decimal("0.02")),
            [LAVS, LPP, PENSIONS_2027, INTEREST_2027],
        ),
    ],
)

Amount = Annotated[float, Field(ge=0, le=1e8)]


class PensionRequest(BaseModel):
    """What the estimate needs; every part is optional, the result says what was left out."""

    model_config = ConfigDict(extra="forbid")
    average_income: Amount | None = Field(
        default=None, description="Average yearly income over the career (AHV), in CHF."
    )
    contribution_years: Annotated[int, Field(ge=1, le=FULL_YEARS)] = Field(
        default=FULL_YEARS, description="AHV contribution years (44 = complete)."
    )
    year: int | None = Field(default=None, description="Year of the amounts; default: this year.")
    birth_year: Annotated[int, Field(ge=1930, le=2015)] | None = None
    sex: Literal["female", "male"] | None = Field(
        default=None, description="Only used for the AVS 21 transitional reference ages."
    )
    age: Annotated[int, Field(ge=15, le=70)] | None = Field(
        default=None, description="Age this year (year minus birth year)."
    )
    annual_salary: Amount | None = Field(
        default=None, description="Current yearly salary, for the BVG projection."
    )
    bvg_capital: Amount | None = Field(default=None, description="Current BVG retirement assets.")
    bvg_interest_rate: Annotated[float, Field(ge=0, le=0.1, json_schema_extra=RATIO)] | None = (
        Field(default=None, description="Interest credited each year; default: legal minimum.")
    )
    retirement_age: Annotated[int, Field(ge=58, le=70)] | None = Field(
        default=None, description="Age at which BVG credits stop; default 65."
    )


class ParametersInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    year: int | None = None


class PensionParameters(BaseModel):
    year: int
    min_pension: float
    max_pension: float
    bvg_interest_rate: float = Field(json_schema_extra=RATIO)
    bvg_conversion_rate: float = Field(json_schema_extra=RATIO)
    bvg: payroll.PayrollParameters
    checked_on: dt.date
    notes: list[str]
    sources: list[Source]


def parameters(params: ParametersInput) -> PensionParameters:
    year = params.year or dt.date.today().year
    rule = PARAMETERS.for_year(year)
    bvg = payroll.parameters(payroll.ParametersInput(year=year))
    return PensionParameters(
        year=year,
        min_pension=float(rule.value.min_pension),
        max_pension=float(2 * rule.value.min_pension),
        bvg_interest_rate=float(rule.value.bvg_interest),
        bvg_conversion_rate=float(CONVERSION_RATE),
        bvg=bvg,
        checked_on=CHECKED_ON,
        notes=rule.notes,
        sources=rule.sources,
    )


class CalculateInput(BaseModel):
    request: PensionRequest
    parameters: PensionParameters


class PensionResult(BaseModel):
    year: int
    reference_age_years: float | None = Field(
        description="AHV reference age in years (64.5 = 64 years and 6 months)."
    )
    ahv_monthly: float | None
    ahv_annual_with_13th: float | None
    ahv_scale: str | None
    bvg_years: int | None
    bvg_capital_at_retirement: float | None
    bvg_annual_pension: float | None
    bvg_monthly_pension: float | None
    total_monthly: float | None = Field(description="AHV + BVG per month (13th pension aside).")
    result: float | None
    display: str | None
    assumptions: list[str]


def reference_age(birth_year: int | None, sex: str | None) -> Fraction | None:
    if birth_year is None:
        return None
    if birth_year >= 1964 or sex == "male":
        return Fraction(65)
    if sex is None:
        return None
    if birth_year <= 1960:
        return Fraction(64)
    return 64 + Fraction(3 * (birth_year - 1960), 12)


def ahv_full(m: Decimal, income: Decimal) -> Decimal:
    if income <= 12 * m:
        return m
    if income >= 72 * m:
        return 2 * m
    if income <= 36 * m:
        return m * Decimal(74) / 100 + income * Decimal(13) / 600
    return m * Decimal(104) / 100 + income * Decimal(8) / 600


def _credit(p: payroll.PayrollParameters, age: int) -> Decimal:
    for band in p.bvg_age_credits:
        if band.min_age <= age <= band.max_age:
            return dec(band.rate)
    return Decimal(0)


def calculate(params: CalculateInput) -> PensionResult:
    req, p = params.request, params.parameters
    notes = list(p.notes)
    age = req.age
    if age is None and req.birth_year is not None:
        age = p.year - req.birth_year
    ref = reference_age(req.birth_year, req.sex)
    if req.birth_year is not None and ref is None:
        notes.append(
            "Reference age: 65, except for women born 1960-1963 (64 to 64 and 9 months); "
            "give the sex to know which applies."
        )

    ahv = ahv_year = None
    scale = None
    if req.average_income is not None:
        m = dec(p.min_pension)
        full = ahv_full(m, dec(req.average_income))
        ahv = full * req.contribution_years / FULL_YEARS
        ahv_year = ahv * 13
        scale = f"{req.contribution_years}/{FULL_YEARS}"
        notes.append(
            f"AHV: pension formula of LAVS art. 34 with the {p.year} minimum pension "
            f"{display(p.min_pension)}, on the average income given. The official average "
            "income revalues past incomes and adds education and care credits; the official "
            "tables use income brackets, so the real pension can differ by a few francs or more."
        )
        if req.contribution_years < FULL_YEARS:
            notes.append(
                f"Partial pension approximated as {req.contribution_years}/{FULL_YEARS} of the "
                "full pension (official scales 1-43)."
            )
        notes.append(
            "13th pension: paid in December, one twelfth of the year's pensions (LAVS art. "
            "34ter). Married couples: both pensions together are capped at 150 % of the "
            f"maximum ({display(dec(p.max_pension) * 3 / 2)} a month)."
        )
    else:
        notes.append("AHV not estimated: average yearly income not given.")

    capital = years = None
    if req.annual_salary is not None or req.bvg_capital is not None:
        if age is None:
            raise ToolError("The BVG projection needs the age (or the birth year).")
        retire = req.retirement_age or 65
        years = max(0, retire - age)
        rate = dec(
            req.bvg_interest_rate if req.bvg_interest_rate is not None else p.bvg_interest_rate
        )
        coordinated = (
            payroll.coordinated_salary(p.bvg, dec(req.annual_salary))
            if req.annual_salary is not None
            else None
        )
        capital = dec(req.bvg_capital or 0)
        for k in range(years):
            capital = capital * (1 + rate)
            if coordinated is not None:
                capital += coordinated * _credit(p.bvg, age + k)
        notes.append(
            f"BVG: legal minimum only, {years} years to age {retire}, interest "
            f"{rate * 100:.2f} % a year on the assets, age credits at each year end on a "
            "constant coordinated salary "
            f"({display(coordinated) if coordinated is not None else 'none'}), conversion "
            "rate 6.8 % (LPP art. 14). Pension funds usually insure more and convert at "
            "their own rate: their annual certificate gives the real figures."
        )
        if req.annual_salary is not None and coordinated is None:
            notes.append("Salary not above the BVG entry threshold: no age credits.")
        if req.sex == "female" and ref is not None and ref < 65:
            notes.append("BVG credits counted to the age given (default 65).")
    else:
        notes.append("BVG not estimated: neither salary nor current assets given.")

    bvg_year = capital * CONVERSION_RATE if capital is not None else None
    bvg_month = bvg_year / 12 if bvg_year is not None else None
    parts = [x for x in (ahv, bvg_month) if x is not None]
    total = sum(parts, Decimal(0)) if parts else None
    notes.append(
        f"Amounts of {p.year}, checked on {p.checked_on}; pensions are adjusted to "
        "prices and wages about every two years. Not financial advice."
    )
    return PensionResult(
        year=p.year,
        reference_age_years=float(ref) if ref is not None else None,
        ahv_monthly=money(ahv) if ahv is not None else None,
        ahv_annual_with_13th=money(ahv_year) if ahv_year is not None else None,
        ahv_scale=scale,
        bvg_years=years,
        bvg_capital_at_retirement=money(capital) if capital is not None else None,
        bvg_annual_pension=money(bvg_year) if bvg_year is not None else None,
        bvg_monthly_pension=money(bvg_month) if bvg_month is not None else None,
        total_monthly=money(total) if total is not None else None,
        result=money(total) if total is not None else None,
        display=display(cents(total)) if total is not None else None,
        assumptions=notes,
    )


class VerifyInput(BaseModel):
    request: PensionRequest
    parameters: PensionParameters
    computed: PensionResult


def verify(params: VerifyInput) -> Verification:
    """AHV: both branches of the formula, then clamped; BVG: future value of the assets plus
    the sum of each credit's future value, with fractions (no year-by-year loop state)."""
    req, p, c = params.request, params.parameters, params.computed
    checks = []
    if req.average_income is not None and c.ahv_monthly is not None:
        m, y = exact(p.min_pension), exact(req.average_income)
        low = m * Fraction(74, 100) + y * Fraction(13, 600)
        high = m * Fraction(104, 100) + y * Fraction(8, 600)
        full = min(max(low if y <= 36 * m else high, m), 2 * m)
        monthly = full * req.contribution_years / FULL_YEARS
        checks.append(check("ahv_monthly", monthly, c.ahv_monthly, Tolerance(absolute=0.005)))
        if c.ahv_annual_with_13th is not None:
            checks.append(
                check(
                    "ahv_annual_with_13th",
                    monthly * 13,
                    c.ahv_annual_with_13th,
                    Tolerance(absolute=0.005),
                )
            )
    if c.bvg_capital_at_retirement is not None and c.bvg_years is not None:
        age = req.age if req.age is not None else p.year - (req.birth_year or p.year)
        n = c.bvg_years
        i = exact(
            req.bvg_interest_rate if req.bvg_interest_rate is not None else p.bvg_interest_rate
        )
        total = exact(req.bvg_capital or 0) * (1 + i) ** n
        if req.annual_salary is not None:
            b, s = p.bvg, exact(req.annual_salary)
            if s > exact(b.bvg_entry_threshold):
                coord = max(
                    min(s, exact(b.bvg_max_salary)) - exact(b.bvg_coordination_deduction),
                    exact(b.bvg_min_coordinated_salary),
                )
                for k in range(n):
                    rate = next(
                        (
                            exact(x.rate)
                            for x in b.bvg_age_credits
                            if x.min_age <= age + k <= x.max_age
                        ),
                        Fraction(0),
                    )
                    total += coord * rate * (1 + i) ** (n - 1 - k)
        checks.append(
            check(
                "bvg_capital_at_retirement",
                total,
                c.bvg_capital_at_retirement,
                Tolerance(absolute=0.005),
            )
        )
        if c.bvg_annual_pension is not None:
            checks.append(
                check(
                    "bvg_annual_pension",
                    total * Fraction(68, 1000),
                    c.bvg_annual_pension,
                    Tolerance(absolute=0.005),
                )
            )
    return verification(checks, "independent recomputation with exact fractions")


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "pension.parameters",
        description="Swiss pension parameters for a year (minimum AHV pension, BVG minimum "
        "interest and amounts) from pinned official tables, with sources.",
        kind=ValueKind.RETRIEVED,
    )(parameters)
    registry.tool(
        "pension.estimate",
        description="Estimate the AHV pension (LAVS art. 34, 13th pension), the BVG legal "
        "minimum pension and the reference age.",
    )(calculate)
    registry.tool(
        "pension.verify",
        description="Recompute a pension.estimate result independently with exact fractions.",
        kind=ValueKind.VALIDATED,
    )(verify)
