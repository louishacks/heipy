"""Swiss family allowances (allocations familiales, Familienzulagen) by canton.

Amounts are those of the OFAS table "Genres et montants des allocations familiales 2026"
(state 2025-12-12), read on 2026-12-07. The 2027 table was not published yet on that
day, so the table stops at 2026-12-31 and a 2027 request is refused until it is added.

Rules applied (LAFam art. 3, OFAS table footnotes):
- child allowance from birth to the end of the month of the 16th birthday;
- training allowance for a child in post-compulsory training, from age 15 (and from 16
  in any case if in training) to the end of the month of the 25th birthday;
- ZH, LU: a higher child allowance from 12 years; ZG: a higher training allowance from 18;
- FR, VD, VS, NE, GE: a higher amount from the third child;
- birth and adoption allowances only where the canton pays them; VD, VS: the second amount
  is per child for multiple births; GE: from the third child.

Ages are completed years; the month-by-month start and end are not modelled.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.rules import Period, RuleTable, fedlex
from peritus.tools.money import cents, display
from peritus.tools.registry import ToolRegistry
from peritus.verify import EXACT, HALF_CENTIME, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 7)
Canton = Literal[
    "AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE", "NW", "OW",
    "SG", "SH", "SO", "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH",
]  # fmt: skip
Mode = Literal["flat", "age12", "training18", "rank3"]


class CantonRates(BaseModel):
    """Monthly amounts; `*_high` is the second amount of the table (see `mode`)."""

    child: int
    child_high: int | None = None
    training: int
    training_high: int | None = None
    birth: int | None = None
    birth_high: int | None = None
    adoption: int | None = None
    adoption_high: int | None = None
    mode: Mode = "flat"
    birth_high_from_third: bool = Field(
        default=False,
        description="birth_high from the third child (GE), else per child "
        "of a multiple birth (VD, VS).",
    )


def _r(
    child: int | tuple[int, int],
    training: int | tuple[int, int],
    birth: int | tuple[int, int] | None = None,
    adoption: int | tuple[int, int] | None = None,
    mode: Mode = "flat",
) -> CantonRates:
    def pair(x: int | tuple[int, int] | None) -> tuple[int | None, int | None]:
        return x if isinstance(x, tuple) else (x, None)

    c, ch = pair(child)
    t, th = pair(training)
    b, bh = pair(birth)
    a, ah = pair(adoption)
    assert c is not None and t is not None
    return CantonRates(
        child=c, child_high=ch, training=t, training_high=th, birth=b, birth_high=bh,
        adoption=a, adoption_high=ah, mode=mode,
    )  # fmt: skip


RATES_2026: dict[str, CantonRates] = {
    "ZH": _r((215, 268), 268, mode="age12"),
    "BE": _r(250, 310),
    "LU": _r((215, 260), 268, 1075, 1075, mode="age12"),
    "UR": _r(240, 290, 1200, 1200),
    "SZ": _r(230, 280, 1000),
    "OW": _r(220, 270),
    "NW": _r(258, 311),
    "GL": _r(215, 268),
    "ZG": _r(330, (330, 385), mode="training18"),
    "FR": _r((265, 285), (325, 345), 1500, 1500, mode="rank3"),
    "SO": _r(215, 268),
    "BS": _r(275, 325),
    "BL": _r(215, 268),
    "SH": _r(230, 290),
    "AR": _r(230, 280),
    "AI": _r(245, 298),
    "SG": _r(245, 298),
    "GR": _r(240, 290),
    "AG": _r(225, 278),
    "TG": _r(215, 280),
    "TI": _r(215, 268),
    "VD": _r((322, 365), (425, 468), (1617, 3234), (1617, 3234), mode="rank3"),
    "VS": _r((327, 435), (477, 585), (2142, 3213), (2142, 3213), mode="rank3"),
    "NE": _r((240, 270), (320, 350), 1200, 1200, mode="rank3"),
    "GE": _r((311, 411), (415, 515), (2073, 3073), (2073, 3073), mode="rank3").model_copy(
        update={"birth_high_from_third": True}
    ),
    "JU": _r(275, 325, 1500, 1500),
}
FEDERAL_MINIMUM = (215, 268)

OFAS_2026 = Source(
    url="https://www.bsv.admin.ch/dam/fr/sd-web/acU7RgJgeisY/"
    "Arten%20und%20Ans%C3%A4tze%20der%20Familienzulagen_2026.pdf",
    institution="Federal Social Insurance Office (OFAS/BSV)",
    title="Genres et montants des allocations familiales 2026 (state 2025-12-12), table 1",
    retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
    period="2026",
)
LAFAM = fedlex(
    "2008/51_51_51",
    "SR 836.2",
    "LAFam art. 3 (child allowance to 16, training allowance 15 to 25) and art. 5 "
    "(minimum 215 / 268)",
    CHECKED_ON,
)

ALLOWANCES = RuleTable(
    "family allowance amounts",
    checked_on=CHECKED_ON,
    periods=[Period(dt.date(2026, 1, 1), dt.date(2026, 12, 31), RATES_2026, [OFAS_2026, LAFAM])],
)


class Child(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age: Annotated[int, Field(ge=0, le=30)] = Field(description="Age in completed years.")
    in_training: bool = Field(
        default=False, description="In post-compulsory training (apprenticeship, school...)."
    )


class FamilyRequest(BaseModel):
    """Children of one entitled person, oldest first, and the canton of the employer."""

    model_config = ConfigDict(extra="forbid")
    canton: Canton
    year: Annotated[int, Field(ge=2026, le=2100)] = 2026
    children: Annotated[list[Child], Field(min_length=1, max_length=15)]
    births: Annotated[int, Field(ge=0, le=8)] = Field(
        default=0,
        description="Children born this year (one-off birth allowance); they are the last "
        "ones listed in children.",
    )

    @model_validator(mode="after")
    def _births(self) -> FamilyRequest:
        if self.births > len(self.children):
            raise ValueError("births cannot exceed the number of children")
        return self


class ChildAllowance(BaseModel):
    rank: int
    age: int
    kind: Literal["child", "training", "none"]
    monthly: int


class FamilyResult(BaseModel):
    canton: str
    year: int
    children: list[ChildAllowance]
    monthly_total: int
    yearly_total: int
    birth_allowance: int | None = Field(description="One-off; None where the canton pays none.")
    result: int
    display: str
    assumptions: list[str]
    sources: list[Source]


def _kind(child: Child) -> Literal["child", "training", "none"]:
    if child.in_training and 15 <= child.age <= 25:
        return "training"
    if child.age < 16:
        return "child"
    return "none"


def _monthly(rates: CantonRates, child: Child, rank: int) -> int:
    kind = _kind(child)
    if kind == "none":
        return 0
    base = rates.training if kind == "training" else rates.child
    high = rates.training_high if kind == "training" else rates.child_high
    if high is None:
        return base
    if rates.mode == "rank3":
        return high if rank >= 3 else base
    if rates.mode == "age12" and kind == "child":
        return high if child.age >= 12 else base
    if rates.mode == "training18" and kind == "training":
        return high if child.age >= 18 else base
    return base


def _birth(rates: CantonRates, req: FamilyRequest) -> int | None:
    if rates.birth is None:
        return None
    if req.births == 0:
        return 0
    if rates.birth_high is None:
        return rates.birth * req.births
    if rates.birth_high_from_third:  # GE: children born this year are the last listed
        first_rank = len(req.children) - req.births + 1
        return sum(
            rates.birth_high if rank >= 3 else rates.birth
            for rank in range(first_rank, first_rank + req.births)
        )
    return (rates.birth_high if req.births > 1 else rates.birth) * req.births


def allowances(params: FamilyRequest) -> FamilyResult:
    try:
        rule = ALLOWANCES.for_year(params.year)
    except ToolError as err:
        raise ToolError(
            f"Family allowance amounts for {params.year} are not pinned yet (only 2026; the "
            "OFAS publishes the next table in December)."
        ) from err
    rates = rule.value[params.canton]
    lines = [
        ChildAllowance(rank=i, age=c.age, kind=_kind(c), monthly=_monthly(rates, c, i))
        for i, c in enumerate(params.children, start=1)
    ]
    total = sum(x.monthly for x in lines)
    birth = _birth(rates, params)
    notes = [
        f"Amounts of the canton {params.canton} in {params.year} (OFAS table); the canton "
        "of the employer applies to employees, the canton of residence to people without "
        "gain. Federal minimum: CHF 215 child, CHF 268 training a month.",
        "Child allowance up to 16; training allowance from 15 to 25 while in "
        "post-compulsory training. Ages in completed years: the exact first and last "
        "months are not modelled.",
        "Children counted oldest first for the higher amount from the third child.",
        "Only one allowance per child: when both parents work, the law sets who receives it.",
        "Special cases are not covered: disabled children 16 to 20, agriculture (LFA), "
        "unemployment supplements, children abroad.",
        *rule.notes,
    ]
    if birth is None and params.births:
        notes.append(f"The canton {params.canton} pays no birth allowance.")
    word = f"{display(total)} a month"
    return FamilyResult(
        canton=params.canton,
        year=params.year,
        children=lines,
        monthly_total=total,
        yearly_total=total * 12,
        birth_allowance=birth,
        result=total,
        display=word + (f" + birth allowance {display(birth)}" if birth else ""),
        assumptions=notes,
        sources=rule.sources,
    )


class FamilyVerifyInput(BaseModel):
    request: FamilyRequest
    computed: FamilyResult


def verify(params: FamilyVerifyInput) -> Verification:
    """Each child again from the raw table row, with the conditions written out."""
    req, out = params.request, params.computed
    r = ALLOWANCES.for_year(req.year).value[req.canton]
    expected = 0
    for rank, c in enumerate(req.children, start=1):
        training = c.in_training and c.age >= 15 and c.age <= 25
        if not training and c.age >= 16:
            continue
        if training:
            hi = r.training_high is not None and (
                (r.mode == "rank3" and rank >= 3) or (r.mode == "training18" and c.age >= 18)
            )
            expected += r.training_high if hi and r.training_high else r.training
        else:
            hi = r.child_high is not None and (
                (r.mode == "rank3" and rank >= 3) or (r.mode == "age12" and c.age >= 12)
            )
            expected += r.child_high if hi and r.child_high else r.child
    minimum = sum(
        FEDERAL_MINIMUM[1] if c.in_training and 15 <= c.age <= 25 else FEDERAL_MINIMUM[0]
        for c in req.children
        if (c.in_training and 15 <= c.age <= 25) or c.age < 16
    )
    return verification(
        [
            check("monthly_total", expected, out.monthly_total, EXACT),
            check("yearly_total", expected * 12, out.yearly_total, EXACT),
            check("below_federal_minimum", 0, max(0, minimum - out.monthly_total), EXACT),
        ],
        "each child recomputed from the table row; total compared with the federal minimum",
    )


# --------------------------------------------------------------------------- parental leave

APG_MAX_DAY = 220
APG_DAYS = {"mother": 98, "other_parent": 14}
AHV_IV_CENTRE = Source(
    url="https://www.ahv-iv.ch/fr/Assurances-sociales/"
    "Prestations-du-r%C3%A9gime-des-APG-AMat-AAP-APC-AAdop/Allocation-de-maternit%C3%A9",
    institution="AHV/IV information centre (Centre d'information AVS/AI)",
    title="Maternity and other-parent allowances: 80 % of the income, at most CHF 220 a day; "
    "98 days (mother), 14 daily allowances within six months (other parent)",
    retrieved_at=dt.datetime(2026, 12, 8, tzinfo=dt.UTC),
)
LAPG = fedlex(
    "1952/1021_1046_1050",
    "SR 834.1",
    "LAPG art. 16b-16k (maternity and other-parent allowances)",
    CHECKED_ON,
)


class LeaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parent: Literal["mother", "other_parent"] = Field(
        default="mother",
        description="Mother (maternity) or the father or the mother's wife (other parent).",
    )
    monthly_salary: Annotated[float, Field(gt=0, le=1e7)] | None = Field(
        default=None, description="Average gross monthly salary of an employee."
    )
    yearly_income: Annotated[float, Field(gt=0, le=1e8)] | None = Field(
        default=None, description="Yearly AHV income of a self-employed person."
    )

    @model_validator(mode="after")
    def _one_income(self) -> LeaveRequest:
        if (self.monthly_salary is None) == (self.yearly_income is None):
            raise ValueError("give either monthly_salary or yearly_income")
        return self


class LeaveResult(BaseModel):
    parent: str
    days: int
    daily_allowance: float
    capped: bool
    total: float
    result: float = Field(description="Total of the daily allowances.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _daily(req: LeaveRequest) -> Fraction:
    if req.monthly_salary is not None:
        raw = exact(req.monthly_salary) * Fraction(8, 10) / 30
    else:
        raw = exact(req.yearly_income or 0) * Fraction(8, 10) / 360
    return min(raw, Fraction(APG_MAX_DAY))


def parental_leave(params: LeaveRequest) -> LeaveResult:
    daily = _daily(params)
    days = APG_DAYS[params.parent]
    capped = daily == APG_MAX_DAY
    total = daily * days
    who = "Maternity allowance" if params.parent == "mother" else "Other-parent allowance"
    span = (
        "98 days (14 weeks) from the birth, ending early if work resumes"
        if params.parent == "mother"
        else "14 daily allowances (2 weeks), taken within six months of the birth"
    )
    notes = [
        f"80 % of the average income before the birth, at most CHF {APG_MAX_DAY} a day "
        "(reached from CHF 8,250 a month or CHF 99,000 a year).",
        f"{span}.",
        "Conditions: insured under AHV for the nine months before the birth (less for a "
        "premature birth) and gainfully employed for at least five of them.",
        "AHV/IV/EO and ALV contributions are deducted from the allowance; the employer or "
        "a collective agreement may pay more. The compensation office's own rounding may "
        "differ by a few centimes.",
    ]
    return LeaveResult(
        parent=params.parent,
        days=days,
        daily_allowance=float(cents(Decimal(daily.numerator) / Decimal(daily.denominator))),
        capped=capped,
        total=float(cents(Decimal(total.numerator) / Decimal(total.denominator))),
        result=float(cents(Decimal(total.numerator) / Decimal(total.denominator))),
        display=f"{who}: {display(float(daily))} a day for {days} days = {display(float(total))}",
        assumptions=notes,
        sources=[AHV_IV_CENTRE, LAPG],
    )


class LeaveVerifyInput(BaseModel):
    request: LeaveRequest
    computed: LeaveResult


def verify_leave(params: LeaveVerifyInput) -> Verification:
    """Income per day the other way round: monthly x 12 / 360 equals monthly / 30."""
    r, c = params.request, params.computed
    yearly = (
        exact(r.monthly_salary) * 12
        if r.monthly_salary is not None
        else exact(r.yearly_income or 0)
    )
    daily = min(yearly / 360 * Fraction(4, 5), Fraction(APG_MAX_DAY))
    days = 98 if r.parent == "mother" else 14
    return verification(
        [
            check("days", days, c.days, EXACT),
            check("total", daily * days, c.total, HALF_CENTIME),
        ],
        "daily allowance from the yearly income / 360",
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "family.allowances",
        description="Swiss family allowances of a canton: child and training allowance per "
        "child and month, birth allowance.",
    )(allowances)
    registry.tool(
        "family.verify",
        description="Recompute family allowances from the table.",
        kind=ValueKind.VALIDATED,
    )(verify)
    registry.tool(
        "family.parental_leave",
        description="Maternity or other-parent allowance (APG/EO): daily amount and total.",
    )(parental_leave)
    registry.tool(
        "family.verify_parental_leave",
        description="Recompute a parental-leave allowance.",
        kind=ValueKind.VALIDATED,
    )(verify_leave)
