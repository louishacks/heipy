"""Swiss payroll: employee deductions, net salary and employer cost for the federal social
insurances (AHV/IV/EO, unemployment insurance, BVG legal minimum), plus the federal minimum
family allowances.

The parameters are a pinned table per year, copied from the official texts with their
sources. `payroll.parameters` returns the year's parameters (labelled `retrieved`);
`payroll.calculate` computes with exact decimals; `payroll.verify` recomputes net salary
and employer cost with fractions, independently.

Not covered, because they depend on the insurer, the pension fund or the canton: accident
insurance premiums (optional input rates), daily sickness insurance, pension-fund rules
above the legal minimum and risk premiums, cantonal family-allowance contributions
(optional input rate), administrative fees, withholding tax.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from peritus.result import Source, ValueKind
from peritus.rules import Period, RuleTable, fedlex
from peritus.tools.money import cents, dec, display, money, percent
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO
from peritus.verify import HALF_CENTIME, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 7)


def _law(eli: str, sr: str, title: str) -> Source:
    return fedlex(eli, sr, title, CHECKED_ON)


SOURCES = [
    _law("63/837_843_843", "SR 831.10", "LAVS art. 5: AHV contribution 4.35 % on salary"),
    _law("1959/827_857_845", "SR 831.20", "LAI art. 3: IV contribution 1.4 %"),
    Source(
        url="https://www.bsv.admin.ch/dam/de/sd-web/p1k1Z4DTI902/Entwicklung_Beitragss%C3%A4tze_2026.pdf",
        institution="Federal Social Insurance Office (BSV/OFAS)",
        title="Entwicklung der Beitragssätze 2026 (AHV 8.7 %, IV 1.4 %, EO 0.5 %, ALV 2.2 %)",
        retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
        period="2026",
    ),
    _law(
        "1982/2184_2184_2184",
        "SR 837.0",
        "LACI art. 3: ALV 2.2 %, split equally, up to the maximum insured UVG earnings",
    ),
    _law("1983/38_38_38", "SR 832.202", "OLAA art. 22: maximum insured earnings CHF 148,200"),
    _law(
        "1983/797_797_797",
        "SR 831.40",
        "LPP art. 7, 8, 16: entry threshold, coordinated "
        "salary, age credits (amounts in force since 2025-01-01)",
    ),
    _law(
        "2008/51",
        "SR 836.2",
        "LAFam art. 5: minimum family allowances CHF 215 / 268 (since 2025-01-01)",
    ),
]


class _Year(BaseModel):
    ahv: Decimal  # per side
    iv: Decimal
    eo: Decimal
    alv: Decimal
    alv_cap: Decimal  # annual
    bvg_threshold: Decimal
    bvg_coordination: Decimal
    bvg_max_salary: Decimal
    bvg_min_coordinated: Decimal
    bvg_age_credits: tuple[tuple[int, int, Decimal], ...]
    child_allowance: Decimal  # per month
    training_allowance: Decimal


_SAME_2025_2026 = _Year(
    ahv=Decimal("0.0435"),
    iv=Decimal("0.007"),
    eo=Decimal("0.0025"),
    alv=Decimal("0.011"),
    alv_cap=Decimal("148200"),
    bvg_threshold=Decimal("22680"),
    bvg_coordination=Decimal("26460"),
    bvg_max_salary=Decimal("90720"),
    bvg_min_coordinated=Decimal("3780"),
    bvg_age_credits=(
        (25, 34, Decimal("0.07")),
        (35, 44, Decimal("0.10")),
        (45, 54, Decimal("0.15")),
        (55, 65, Decimal("0.18")),
    ),
    child_allowance=Decimal("215"),
    training_allowance=Decimal("268"),
)
# 2027: pensions +1.59 %, so the BVG amounts follow (LPP art. 9, OPP 2 art. 5); the
# contribution rates, the ALV ceiling and the family-allowance minimums do not change.
_2027 = _SAME_2025_2026.model_copy(
    update={
        "bvg_threshold": Decimal("23040"),
        "bvg_coordination": Decimal("26880"),
        "bvg_max_salary": Decimal("92160"),
        "bvg_min_coordinated": Decimal("3840"),
    }
)
SOURCES_2027 = [
    SOURCES[0],
    SOURCES[1],
    SOURCES[3],
    SOURCES[4],
    _law(
        "1983/797_797_797",
        "SR 831.40",
        "LPP art. 7, 8, 16: entry threshold, coordinated salary, age credits",
    ),
    Source(
        url="https://www.admin.ch/fr/newnsb/BqB41FVYi5FB",
        institution="Federal Council / Federal Social Insurance Office (OFAS)",
        title="Press release 2026-10-02 and OFAS fact sheet 'Montants valables à partir du "
        "1er janvier 2027': BVG entry threshold 23,040, coordination deduction 26,880, "
        "minimum coordinated salary 3,840",
        retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
        period="2027",
    ),
    Source(
        url="https://www.caisseavsne.ch/fr/Services/Chiffres-cles/Chiffres-cles.html",
        institution="Caisse cantonale neuchâteloise de compensation",
        title="Chiffres-clés des assurances sociales au 1er janvier 2027: rates unchanged "
        "(AHV 4.35 %, IV 0.70 %, EO 0.25 %, ALV 1.10 % up to 148,200), BVG upper limit 92,160",
        retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
        period="2027",
    ),
    SOURCES[6],
]
# Pinned through 2027: the table must be extended each January.
PARAMETERS = RuleTable(
    "Swiss payroll parameters",
    checked_on=CHECKED_ON,
    periods=[
        Period(dt.date(2025, 1, 1), dt.date(2026, 12, 31), _SAME_2025_2026, SOURCES),
        Period(dt.date(2027, 1, 1), dt.date(2027, 12, 31), _2027, SOURCES_2027),
    ],
)

Amount = Annotated[float, Field(ge=0, le=1e9)]
OptionalRate = Annotated[float | None, Field(default=None, ge=0, le=0.1, json_schema_extra=RATIO)]


# --------------------------------------------------------------------------- parameters


class ParametersInput(BaseModel):
    """Takes the whole skill input; only `year` matters."""

    model_config = ConfigDict(extra="ignore")
    year: int | None = None


class AgeCredit(BaseModel):
    min_age: int
    max_age: int
    rate: float = Field(json_schema_extra=RATIO)


class PayrollParameters(BaseModel):
    year: int
    ahv_rate: float = Field(
        description="Per side (employee and employer).", json_schema_extra=RATIO
    )
    iv_rate: float = Field(json_schema_extra=RATIO)
    eo_rate: float = Field(json_schema_extra=RATIO)
    alv_rate: float = Field(json_schema_extra=RATIO)
    alv_max_salary: float
    bvg_entry_threshold: float
    bvg_coordination_deduction: float
    bvg_max_salary: float
    bvg_min_coordinated_salary: float
    bvg_age_credits: list[AgeCredit]
    child_allowance_min: float
    training_allowance_min: float
    checked_on: dt.date
    notes: list[str] = Field(default_factory=list)
    sources: list[Source]


def parameters(params: ParametersInput) -> PayrollParameters:
    year = params.year or dt.date.today().year
    rule = PARAMETERS.for_year(year)
    p = rule.value
    return PayrollParameters(
        year=year,
        ahv_rate=float(p.ahv),
        iv_rate=float(p.iv),
        eo_rate=float(p.eo),
        alv_rate=float(p.alv),
        alv_max_salary=float(p.alv_cap),
        bvg_entry_threshold=float(p.bvg_threshold),
        bvg_coordination_deduction=float(p.bvg_coordination),
        bvg_max_salary=float(p.bvg_max_salary),
        bvg_min_coordinated_salary=float(p.bvg_min_coordinated),
        bvg_age_credits=[
            AgeCredit(min_age=a, max_age=b, rate=float(r)) for a, b, r in p.bvg_age_credits
        ],
        child_allowance_min=float(p.child_allowance),
        training_allowance_min=float(p.training_allowance),
        checked_on=CHECKED_ON,
        notes=rule.notes,
        sources=[s.model_copy(update={"period": s.period or str(year)}) for s in rule.sources],
    )


# --------------------------------------------------------------------------- request


class PayrollRequest(BaseModel):
    """A gross salary and the facts the deductions depend on."""

    model_config = ConfigDict(extra="forbid")
    gross_salary: Amount = Field(description="Gross salary per period (see `period`).")
    period: Literal["month", "year"] = "month"
    salaries_per_year: Annotated[int, Field(ge=12, le=14)] = Field(
        default=12, description="Number of salaries a year (13 with a 13th salary)."
    )
    age: Annotated[int, Field(ge=15, le=80)] | None = Field(
        default=None,
        description="BVG age: calendar year minus year of birth. Without it, no BVG credit.",
    )
    year: int | None = Field(default=None, description="Calendar year; default: current year.")
    accident_nonoccupational_rate: OptionalRate = Field(
        description="Employee's non-occupational accident premium rate (NBU, AANP, INP), if known."
    )
    accident_occupational_rate: OptionalRate = Field(
        description="Employer's occupational accident premium rate (BU/AAP), if known."
    )
    family_compensation_rate: OptionalRate = Field(
        description="Employer's cantonal family-allowance contribution rate (FAK/CAF), if known."
    )
    children_under_16: Annotated[int, Field(ge=0, le=20)] = 0
    children_in_training: Annotated[int, Field(ge=0, le=20)] = Field(
        default=0, description="Children aged 16 to 25 in education or training."
    )


class CalculateInput(BaseModel):
    request: PayrollRequest
    parameters: PayrollParameters


class Line(BaseModel):
    item: str
    base: float = Field(description="Annual amount the rate applies to.")
    rate: float = Field(json_schema_extra=RATIO)
    annual: float
    per_salary: float


class PayrollResult(BaseModel):
    year: int
    gross_annual: float
    gross_per_salary: float
    salaries_per_year: int
    employee_deductions: list[Line]
    employer_contributions: list[Line]
    total_deductions_annual: float
    total_deductions_per_salary: float
    net_annual: float
    net_per_salary: float
    employer_cost_annual: float
    employer_cost_per_salary: float
    bvg_coordinated_salary: float | None
    family_allowances_min_per_month: float
    result: float = Field(description="Net salary per salary payment.")
    display: str
    assumptions: list[str]


# --------------------------------------------------------------------------- calculation


def _age_credit(p: PayrollParameters, age: int) -> Decimal | None:
    for band in p.bvg_age_credits:
        if band.min_age <= age <= band.max_age:
            return dec(band.rate)
    return None


def coordinated_salary(p: PayrollParameters, annual: Decimal) -> Decimal | None:
    """BVG coordinated salary (art. 8 LPP), or None below the entry threshold (art. 7)."""
    if annual <= dec(p.bvg_entry_threshold):
        return None
    insured = min(annual, dec(p.bvg_max_salary)) - dec(p.bvg_coordination_deduction)
    return max(insured, dec(p.bvg_min_coordinated_salary))


def calculate(params: CalculateInput) -> PayrollResult:
    req, p = params.request, params.parameters
    n = req.salaries_per_year
    annual = dec(req.gross_salary) * (n if req.period == "month" else 1)
    notes: list[str] = list(p.notes)

    def line(item: str, base: Decimal, rate: Decimal) -> Line:
        amount = base * rate
        return Line(
            item=item,
            base=money(base),
            rate=float(rate),
            annual=money(amount),
            per_salary=money(amount / n),
        )

    ahv_iv_eo = dec(p.ahv_rate) + dec(p.iv_rate) + dec(p.eo_rate)
    alv_base = min(annual, dec(p.alv_max_salary))
    employee = [line("AHV/IV/EO", annual, ahv_iv_eo), line("ALV", alv_base, dec(p.alv_rate))]
    employer = [line("AHV/IV/EO", annual, ahv_iv_eo), line("ALV", alv_base, dec(p.alv_rate))]
    if annual > dec(p.alv_max_salary):
        notes.append(
            f"ALV is due only up to {display(p.alv_max_salary)} a year; no solidarity "
            "contribution above it."
        )

    coordinated = coordinated_salary(p, annual)
    if coordinated is None:
        notes.append(
            f"Annual salary {display(annual)} is not above the BVG entry threshold "
            f"{display(p.bvg_entry_threshold)}: no compulsory BVG."
        )
    elif req.age is None:
        notes.append("Age not given: the BVG age credit is not included.")
    else:
        credit = _age_credit(p, req.age)
        if credit is None:
            notes.append(
                f"BVG age {req.age}: no age credit (savings start in the year after the 24th "
                "birthday and end at the reference age); risk premiums are not included."
            )
        else:
            half = credit / 2
            employee.append(line(f"BVG age credit (half of {percent(credit)})", coordinated, half))
            employer.append(line(f"BVG age credit (half of {percent(credit)})", coordinated, half))
            notes.append(
                "BVG: legal minimum age credit on the coordinated salary, split equally "
                "(the employer must pay at least half, art. 66 LPP). Pension funds usually "
                "insure more and add risk premiums: use the fund's own rates when known."
            )

    uv_cap = dec(p.alv_max_salary)  # UVG maximum insured earnings, same amount
    if req.accident_nonoccupational_rate is not None:
        employee.append(
            line(
                "UVG non-occupational accident",
                min(annual, uv_cap),
                dec(req.accident_nonoccupational_rate),
            )
        )
    if req.accident_occupational_rate is not None:
        employer.append(
            line(
                "UVG occupational accident",
                min(annual, uv_cap),
                dec(req.accident_occupational_rate),
            )
        )
    if req.family_compensation_rate is not None:
        employer.append(line("Family compensation fund", annual, dec(req.family_compensation_rate)))
    missing = [
        label
        for label, value in (
            ("non-occupational accident premium", req.accident_nonoccupational_rate),
            ("occupational accident premium", req.accident_occupational_rate),
            ("cantonal family-allowance contribution", req.family_compensation_rate),
        )
        if value is None
    ]
    if missing:
        notes.append("Not included (rate not given): " + ", ".join(missing) + ".")
    notes.append(
        "Not included: daily sickness insurance, administrative fees, withholding tax, "
        "pension-fund contributions above the legal minimum."
    )

    deductions = sum((dec(x.base) * dec(x.rate) for x in employee), Decimal(0))
    employer_total = sum((dec(x.base) * dec(x.rate) for x in employer), Decimal(0))
    net = annual - deductions
    cost = annual + employer_total
    allowances = (
        dec(p.child_allowance_min) * req.children_under_16
        + dec(p.training_allowance_min) * req.children_in_training
    )
    if allowances:
        notes.append(
            "Family allowances: federal minimum per month (LAFam art. 5), paid on top of "
            "the salary; most cantons pay more."
        )
    if n != 12:
        notes.append(
            f"Per-salary amounts are the annual amounts divided by {n}; payroll software "
            "may spread the 13th salary differently."
        )
    notes.append(f"Parameters for {p.year}, checked on {p.checked_on}.")
    return PayrollResult(
        year=p.year,
        gross_annual=money(annual),
        gross_per_salary=money(annual / n),
        salaries_per_year=n,
        employee_deductions=employee,
        employer_contributions=employer,
        total_deductions_annual=money(deductions),
        total_deductions_per_salary=money(deductions / n),
        net_annual=money(net),
        net_per_salary=money(net / n),
        employer_cost_annual=money(cost),
        employer_cost_per_salary=money(cost / n),
        bvg_coordinated_salary=money(coordinated) if coordinated is not None else None,
        family_allowances_min_per_month=money(allowances),
        result=money(net / n),
        display=display(cents(net / n)),
        assumptions=notes,
    )


# --------------------------------------------------------------------------- verification


class VerifyInput(BaseModel):
    request: PayrollRequest
    parameters: PayrollParameters
    computed: PayrollResult


def expected(req: PayrollRequest, p: PayrollParameters) -> tuple[Fraction, Fraction]:
    """Net salary and employer cost a year, from the request and the parameters with
    fractions, without the lines of `calculate`."""
    f = exact
    annual = f(req.gross_salary) * (req.salaries_per_year if req.period == "month" else 1)
    first = annual * (f(p.ahv_rate) + f(p.iv_rate) + f(p.eo_rate))
    alv = min(annual, f(p.alv_max_salary)) * f(p.alv_rate)
    bvg = Fraction(0)
    if req.age is not None and annual > f(p.bvg_entry_threshold):
        rate = next(
            (f(b.rate) for b in p.bvg_age_credits if b.min_age <= req.age <= b.max_age), None
        )
        if rate is not None:
            coordinated = max(
                min(annual, f(p.bvg_max_salary)) - f(p.bvg_coordination_deduction),
                f(p.bvg_min_coordinated_salary),
            )
            bvg = coordinated * rate / 2
    capped = min(annual, f(p.alv_max_salary))
    nbu = capped * f(req.accident_nonoccupational_rate or 0)
    bu = capped * f(req.accident_occupational_rate or 0)
    fak = annual * f(req.family_compensation_rate or 0)
    net = annual - first - alv - bvg - nbu
    cost = annual + first + alv + bvg + bu + fak
    return net, cost


def verify(params: VerifyInput) -> Verification:
    """Recompute from the request and the parameters with fractions, without the lines."""
    net, cost = expected(params.request, params.parameters)
    c = params.computed
    return verification(
        [
            check("net_annual", net, c.net_annual, HALF_CENTIME),
            check("employer_cost_annual", cost, c.employer_cost_annual, HALF_CENTIME),
        ],
        "independent recomputation with exact fractions",
    )


# --------------------------------------------------------------------------- several employees


class Employee(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(min_length=1, max_length=80)]
    gross_salary: Amount = Field(description="Gross salary per period (see `period`).")
    age: Annotated[int, Field(ge=15, le=80)] | None = Field(
        default=None, description="BVG age (calendar year minus year of birth)."
    )
    salaries_per_year: Annotated[int, Field(ge=12, le=14)] = 12
    children_under_16: Annotated[int, Field(ge=0, le=20)] = 0
    children_in_training: Annotated[int, Field(ge=0, le=20)] = 0


class BatchRequest(BaseModel):
    """Several employees with the rates of the company (one CSV row per employee)."""

    model_config = ConfigDict(extra="forbid")
    employees: Annotated[list[Employee], Field(min_length=1, max_length=500)]
    period: Literal["month", "year"] = "month"
    year: int | None = Field(default=None, description="Calendar year; default: current year.")
    accident_nonoccupational_rate: OptionalRate = Field(
        description="Employees' non-occupational accident premium rate (NBU, AANP, INP)."
    )
    accident_occupational_rate: OptionalRate = Field(
        description="Employer's occupational accident premium rate (BU/AAP)."
    )
    family_compensation_rate: OptionalRate = Field(
        description="Employer's cantonal family-allowance contribution rate (FAK/CAF)."
    )


class BatchInput(BaseModel):
    request: BatchRequest
    parameters: PayrollParameters


class Payslip(BaseModel):
    name: str
    gross_per_salary: float
    deductions_per_salary: float
    net_per_salary: float
    employer_cost_per_salary: float
    net_annual: float
    employer_cost_annual: float


class BatchResult(BaseModel):
    year: int
    payslips: list[Payslip]
    total_gross_annual: float
    total_net_annual: float
    total_employer_cost_annual: float
    result: float = Field(description="Total employer cost a year.")
    display: str
    assumptions: list[str]


def _one(req: BatchRequest, e: Employee) -> PayrollRequest:
    return PayrollRequest(
        gross_salary=e.gross_salary,
        period=req.period,
        salaries_per_year=e.salaries_per_year,
        age=e.age,
        year=req.year,
        accident_nonoccupational_rate=req.accident_nonoccupational_rate,
        accident_occupational_rate=req.accident_occupational_rate,
        family_compensation_rate=req.family_compensation_rate,
        children_under_16=e.children_under_16,
        children_in_training=e.children_in_training,
    )


def batch(params: BatchInput) -> BatchResult:
    req, p = params.request, params.parameters
    slips, gross = [], Decimal(0)
    net_total = cost_total = Decimal(0)
    notes: list[str] = []
    for e in req.employees:
        r = calculate(CalculateInput(request=_one(req, e), parameters=p))
        slips.append(
            Payslip(
                name=e.name,
                gross_per_salary=r.gross_per_salary,
                deductions_per_salary=r.total_deductions_per_salary,
                net_per_salary=r.net_per_salary,
                employer_cost_per_salary=r.employer_cost_per_salary,
                net_annual=r.net_annual,
                employer_cost_annual=r.employer_cost_annual,
            )
        )
        gross += dec(r.gross_annual)
        net_total += dec(r.net_annual)
        cost_total += dec(r.employer_cost_annual)
        notes.extend(n for n in r.assumptions if n not in notes)
    return BatchResult(
        year=p.year,
        payslips=slips,
        total_gross_annual=money(gross),
        total_net_annual=money(net_total),
        total_employer_cost_annual=money(cost_total),
        result=money(cost_total),
        display=f"{len(slips)} payslips; employer cost {display(money(cost_total))} a year",
        assumptions=notes,
    )


class BatchVerifyInput(BaseModel):
    request: BatchRequest
    parameters: PayrollParameters
    computed: BatchResult


def verify_batch(params: BatchVerifyInput) -> Verification:
    """Each employee recomputed with fractions; totals as the sum of the payslips."""
    req, p, c = params.request, params.parameters, params.computed
    checks = []
    for e, slip in zip(req.employees, c.payslips, strict=True):
        net, cost = expected(_one(req, e), p)
        checks.append(check(f"{e.name}: net_annual", net, slip.net_annual, HALF_CENTIME))
        checks.append(
            check(f"{e.name}: employer_cost_annual", cost, slip.employer_cost_annual, HALF_CENTIME)
        )
    checks.append(
        check(
            "total_employer_cost_annual",
            sum((exact(s.employer_cost_annual) for s in c.payslips), Fraction(0)),
            c.total_employer_cost_annual,
            HALF_CENTIME,
        )
    )
    return verification(checks, "each employee recomputed with exact fractions")


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "payroll.parameters",
        description="Swiss social-insurance parameters for a year (AHV/IV/EO, ALV, BVG, "
        "family allowances) from a pinned table of the official texts, with sources.",
        kind=ValueKind.RETRIEVED,
    )(parameters)
    registry.tool(
        "payroll.calculate",
        description="Employee deductions, net salary and employer cost of a Swiss gross "
        "salary for the federal social insurances.",
    )(calculate)
    registry.tool(
        "payroll.verify",
        description="Recompute net salary and employer cost of a payroll.calculate result "
        "independently with exact fractions.",
        kind=ValueKind.VALIDATED,
    )(verify)
    registry.tool(
        "payroll.batch",
        description="Payslips of several employees (one row each): net salary and employer "
        "cost, with totals.",
    )(batch)
    registry.tool(
        "payroll.verify_batch",
        description="Recompute every payslip of payroll.batch with exact fractions.",
        kind=ValueKind.VALIDATED,
    )(verify_batch)
