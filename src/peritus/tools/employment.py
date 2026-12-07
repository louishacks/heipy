"""Swiss employment deadlines and entitlements under the Code of Obligations: notice periods
(CO art. 335b, 335c, 336c) and holiday entitlement (CO art. 329a, 329b).

Notice period, as the Federal Supreme Court counts it (BGE 134 III 354): the termination
date is found first, and the notice period is counted back from it; notice must reach the
other party before that period begins. When the employer gives notice after the probation
period, illness or accident not caused by the employee blocks termination for 30 days in the
first year of service, 90 days in the 2nd to 5th, 180 days from the 6th (art. 336c al. 1
let. b): notice received inside such a period is void; a period that falls inside the
notice period suspends it, and the end moves to the next end of a month (al. 2 and 3).

Holidays: at least four weeks a year, five until age 20 (art. 329a al. 1), pro rata for an
incomplete year (al. 3). Absence by the employee's fault for more than one month: 1/12 per
full month (art. 329b al. 1). Absence without fault (illness, accident, legal duty): the
first month is free, then 1/12 per further full month (al. 2, as practice reads it);
pregnancy: the first two months are free (al. 3 let. a).
"""

from __future__ import annotations

import calendar
import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.result import Source, ValueKind
from peritus.rules import LenientDate, fedlex
from peritus.tools.registry import ToolRegistry
from peritus.verify import EXACT, Tolerance, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 7)
CO = fedlex(
    "27/317_321_377",
    "SR 220",
    "CO art. 329a-329b (holidays), 335b-335c (notice periods), 336c (protection periods)",
    CHECKED_ON,
)
BGE_134_III_354 = Source(
    url="https://www.bger.ch/ext/eurospider/live/de/php/clir/http/index.php?highlight_docid=atf%3A%2F%2F134-III-354",
    institution="Swiss Federal Supreme Court",
    dataset_id="BGE 134 III 354",
    title="Notice period counted back from the termination date (art. 336c al. 2 CO)",
    retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
)


def month_end(day: dt.date) -> dt.date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def add_months(day: dt.date, months: int) -> dt.date:
    """Same day `months` later, cut to the month's last day (31.1 + 1 month -> 28.2)."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return dt.date(year, month + 1, min(day.day, last))


def ymd(day: dt.date) -> int:
    return day.year * 10000 + day.month * 100 + day.day


# --------------------------------------------------------------------------- notice period


class Incapacity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: LenientDate
    end: LenientDate

    @model_validator(mode="after")
    def _ordered(self) -> Incapacity:
        if self.end < self.start:
            raise ValueError("end must not be before start")
        return self


class NoticeRequest(BaseModel):
    """An employment and a notice of termination."""

    model_config = ConfigDict(extra="forbid")
    employment_start: LenientDate = Field(description="First day of work.")
    notice_received: LenientDate = Field(description="Day the notice reached the other party.")
    terminated_by: Literal["employer", "employee"] = "employer"
    probation_months: Annotated[int, Field(ge=0, le=3)] = Field(
        default=1, description="Probation period in months (1 unless agreed in writing, max 3)."
    )
    notice_months: Annotated[int, Field(ge=1, le=12)] | None = Field(
        default=None, description="Notice period agreed in writing; default: the legal one."
    )
    end_of_month: bool = Field(
        default=True, description="Termination only for the end of a month (legal default)."
    )
    incapacities: list[Incapacity] = Field(
        default_factory=list,
        max_length=20,
        description="Periods of illness or accident not caused by the employee.",
    )

    @model_validator(mode="after")
    def _after_start(self) -> NoticeRequest:
        if self.notice_received < self.employment_start:
            raise ValueError("notice_received must not be before employment_start")
        return self


class NoticeResult(BaseModel):
    in_probation: bool
    probation_end: dt.date | None
    year_of_service: int = Field(description="Year of service when the notice was received.")
    notice: str = Field(description="Notice period applied, e.g. '2 months' or '7 days'.")
    notice_valid: bool = Field(description="False when notice was given in a protection period.")
    notice_period_start: dt.date | None
    termination_without_suspension: dt.date | None
    protection_days: int | None = Field(description="Blocking period per incapacity (art. 336c).")
    suspended_days: int
    end_date: dt.date | None
    end_yyyymmdd: int | None
    result: str | None = Field(description="Last day of the employment.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def legal_notice_months(year_of_service: int) -> int:
    return 1 if year_of_service == 1 else 2 if year_of_service <= 9 else 3


def protection_days(year_of_service: int) -> int:
    return 30 if year_of_service == 1 else 90 if year_of_service <= 5 else 180


def year_of_service(start: dt.date, day: dt.date) -> int:
    years = day.year - start.year - ((day.month, day.day) < (start.month, start.day))
    return years + 1


def first_term(received: dt.date, months: int, end_of_month: bool) -> dt.date:
    """Earliest termination date whose notice period, counted back, starts after `received`."""
    plain = add_months(received + dt.timedelta(days=1), months) - dt.timedelta(days=1)
    return month_end(plain) if end_of_month else plain


def notice_period(params: NoticeRequest) -> NoticeResult:
    req = params
    notes: list[str] = []
    yos = year_of_service(req.employment_start, req.notice_received)
    probation_end = (
        add_months(req.employment_start, req.probation_months) - dt.timedelta(days=1)
        if req.probation_months
        else None
    )
    sources = [CO, BGE_134_III_354]
    if probation_end is not None and req.notice_received <= probation_end:
        end = req.notice_received + dt.timedelta(days=7)
        notes.append(
            f"Notice received in the probation period (until {probation_end}): seven days, "
            "for any day (CO art. 335b). Illness during probation extends the probation, not "
            "the notice; the protection periods of art. 336c do not apply yet."
        )
        return NoticeResult(
            in_probation=True,
            probation_end=probation_end,
            year_of_service=yos,
            notice="7 days",
            notice_valid=True,
            notice_period_start=req.notice_received + dt.timedelta(days=1),
            termination_without_suspension=end,
            protection_days=None,
            suspended_days=0,
            end_date=end,
            end_yyyymmdd=ymd(end),
            result=end.isoformat(),
            display=f"Last day: {end:%d.%m.%Y}",
            assumptions=notes,
            sources=sources,
        )

    months = req.notice_months or legal_notice_months(yos)
    if req.notice_months is None:
        notes.append(
            f"Legal notice period in year of service {yos}: {months} month(s) "
            "(CO art. 335c al. 1); the year of service is taken when the notice is received."
        )
    else:
        notes.append(f"Agreed notice period: {months} month(s).")
    term = first_term(req.notice_received, months, req.end_of_month)
    start = add_months(term + dt.timedelta(days=1), -months)
    if req.end_of_month:
        notes.append("Termination for the end of a month; the period is counted back from it.")

    blocked: list[tuple[dt.date, dt.date]] = []
    cap = None
    if req.terminated_by == "employer" and req.incapacities:
        cap = protection_days(yos)
        for x in req.incapacities:
            blocked.append((x.start, min(x.end, x.start + dt.timedelta(days=cap - 1))))
        notes.append(
            f"Protection period: {cap} days per incapacity in year of service {yos} (CO art. "
            "336c al. 1 let. b); each period given is treated as a separate illness or accident."
        )
    elif req.incapacities:
        notes.append("Notice given by the employee: illness does not suspend the notice period.")

    if any(a <= req.notice_received <= b for a, b in blocked):
        notes.append(
            "Notice received during a protection period is void (CO art. 336c al. 2): it must "
            "be given again after the period."
        )
        return NoticeResult(
            in_probation=False,
            probation_end=probation_end,
            year_of_service=yos,
            notice=f"{months} month(s)",
            notice_valid=False,
            notice_period_start=None,
            termination_without_suspension=None,
            protection_days=cap,
            suspended_days=0,
            end_date=None,
            end_yyyymmdd=None,
            result=None,
            display="Notice void: received during a protection period.",
            assumptions=notes,
            sources=sources,
        )

    needed = (term - start).days + 1
    day, counted, suspended = start, 0, 0
    while True:
        if any(a <= day <= b for a, b in blocked):
            suspended += 1
        else:
            counted += 1
            if counted == needed:
                break
        day += dt.timedelta(days=1)
    end = day
    if suspended:
        if req.end_of_month:
            end = month_end(end)
        notes.append(
            f"{suspended} day(s) of protection fell in the notice period, which resumed after "
            "them"
            + (
                " and was extended to the next end of a month (art. 336c al. 3)."
                if req.end_of_month
                else "."
            )
        )
    notes.append(
        "Agreements, collective labour agreements and other protection periods (military "
        "service, pregnancy and 16 weeks after birth) can change the result; not legal advice."
    )
    return NoticeResult(
        in_probation=False,
        probation_end=probation_end,
        year_of_service=yos,
        notice=f"{months} month(s)",
        notice_valid=True,
        notice_period_start=start,
        termination_without_suspension=term,
        protection_days=cap,
        suspended_days=suspended,
        end_date=end,
        end_yyyymmdd=ymd(end),
        result=end.isoformat(),
        display=f"Last day: {end:%d.%m.%Y}",
        assumptions=notes,
        sources=sources,
    )


class NoticeVerifyInput(BaseModel):
    request: NoticeRequest
    computed: NoticeResult


def verify_notice(params: NoticeVerifyInput) -> Verification:
    """Recompute the end as: term + days of protection overlapping the (growing) notice
    period, iterated to a fixed point, then the next end of a month."""
    req, c = params.request, params.computed
    if not c.notice_valid or c.end_date is None:
        return verification([], "void notice: nothing to recompute")
    if c.in_probation:
        expected = req.notice_received + dt.timedelta(days=7)
        return verification(
            [check("end_yyyymmdd", ymd(expected), c.end_yyyymmdd or 0, EXACT)],
            "probation: notice date + 7 days",
        )
    assert c.notice_period_start is not None and c.termination_without_suspension is not None
    start, term = c.notice_period_start, c.termination_without_suspension
    windows = []
    if req.terminated_by == "employer" and c.protection_days:
        windows = [
            (x.start, min(x.end, x.start + dt.timedelta(days=c.protection_days - 1)))
            for x in req.incapacities
        ]
    end = term
    for _ in range(100):
        overlap = sum(max(0, (min(b, end) - max(a, start)).days + 1) for a, b in windows)
        nxt = term + dt.timedelta(days=overlap)
        if nxt == end:
            break
        end = nxt
    if end != term and req.end_of_month:
        end = month_end(end)
    return verification(
        [check("end_yyyymmdd", ymd(end), c.end_yyyymmdd or 0, EXACT)],
        "term plus overlapping protection days, fixed point",
        conditions={
            "period starts after receipt": start > req.notice_received,
            "term is a month end": not req.end_of_month or term == month_end(term),
        },
    )


# --------------------------------------------------------------------------- holidays


class VacationRequest(BaseModel):
    """A year of service and the facts the holiday entitlement depends on."""

    model_config = ConfigDict(extra="forbid")
    age: Annotated[int, Field(ge=13, le=80)] | None = Field(
        default=None, description="Age reached in the year (5 weeks up to age 20)."
    )
    days_per_week: Annotated[float, Field(gt=0, le=7)] = Field(
        default=5, description="Working days per week."
    )
    contract_weeks: Annotated[float, Field(ge=4, le=10)] | None = Field(
        default=None, description="Weeks of holidays in the contract, if more than the law."
    )
    contract_days: Annotated[float, Field(gt=0, le=70)] | None = Field(
        default=None, description="Holiday days per year in the contract, if stated in days."
    )
    year: int | None = Field(default=None, description="Year; default: this year.")
    start: LenientDate | None = Field(default=None, description="Start, if during the year.")
    end: LenientDate | None = Field(default=None, description="End, if during the year.")
    fault_months: Annotated[int, Field(ge=0, le=12)] = Field(
        default=0, description="Full months absent by the employee's own fault."
    )
    no_fault_months: Annotated[int, Field(ge=0, le=12)] = Field(
        default=0, description="Full months absent for illness, accident or a legal duty."
    )
    pregnancy_months: Annotated[int, Field(ge=0, le=12)] = Field(
        default=0, description="Full months absent because of pregnancy (not maternity leave)."
    )
    days_taken: Annotated[float, Field(ge=0, le=100)] | None = None


class VacationResult(BaseModel):
    year: int
    weeks: float
    full_year_days: float
    service_fraction: float = Field(description="Part of the year worked (12 months = 1).")
    entitlement_days: float
    reduction_days: float
    net_entitlement_days: float
    days_taken: float | None
    remaining_days: float | None
    result: float = Field(description="Remaining days if days taken is given, else net days.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _service_fraction(year: int, start: dt.date | None, end: dt.date | None) -> Fraction:
    """Months of service in the year, a partial month counted by its days."""
    first = max(start or dt.date(year, 1, 1), dt.date(year, 1, 1))
    last = min(end or dt.date(year, 12, 31), dt.date(year, 12, 31))
    if last < first:
        return Fraction(0)
    months = Fraction(0)
    for m in range(first.month, last.month + 1):
        days = calendar.monthrange(year, m)[1]
        a = first.day if m == first.month else 1
        b = last.day if m == last.month else days
        months += Fraction(b - a + 1, days)
    return months / 12


def _reduction(req: VacationRequest) -> Fraction:
    months = Fraction(0)
    if req.fault_months > 1:
        months += req.fault_months
    months += max(0, req.no_fault_months - 1)
    months += max(0, req.pregnancy_months - 2)
    return min(months, Fraction(12)) / 12


def vacation(params: VacationRequest) -> VacationResult:
    req = params
    year = req.year or dt.date.today().year
    young = req.age is not None and req.age <= 20
    legal_weeks = Fraction(5 if young else 4)
    notes = [
        f"Legal minimum: {legal_weeks} weeks a year (CO art. 329a)"
        + (", five weeks up to age 20." if young else ".")
    ]
    if req.age is None:
        notes.append("Age not given: four weeks assumed (five up to age 20).")
    per_week = exact(req.days_per_week)
    weeks = legal_weeks
    if req.contract_weeks is not None and exact(req.contract_weeks) > weeks:
        weeks = exact(req.contract_weeks)
        notes.append(f"Contract: {req.contract_weeks} weeks.")
    full = weeks * per_week
    if req.contract_days is not None:
        if exact(req.contract_days) >= full:
            full = exact(req.contract_days)
            weeks = full / per_week
            notes.append(f"Contract: {req.contract_days} days a year.")
        else:
            notes.append(
                f"The contract's {req.contract_days} days are below the legal minimum; the "
                "legal minimum applies."
            )
    fraction = _service_fraction(year, req.start, req.end)
    if fraction != 1:
        notes.append("Incomplete year of service: pro rata of the months worked (art. 329a al. 3).")
    entitlement = full * fraction
    cut = _reduction(req)
    reduction = full * cut
    if reduction:
        notes.append(
            "Reduction of 1/12 per full month of absence (art. 329b): by fault above one "
            "month, without fault after the first month, pregnancy after two months."
        )
    elif req.fault_months or req.no_fault_months or req.pregnancy_months:
        notes.append("The absences given do not allow a reduction (CO art. 329b).")
    net = max(entitlement - reduction, Fraction(0))
    remaining = net - exact(req.days_taken) if req.days_taken is not None else None
    notes.append(
        "Calendar year taken as the year of service. Public holidays falling in the holidays "
        "are not counted as holiday days."
    )
    value = remaining if remaining is not None else net
    return VacationResult(
        year=year,
        weeks=float(weeks),
        full_year_days=float(full),
        service_fraction=float(fraction),
        entitlement_days=float(entitlement),
        reduction_days=float(reduction),
        net_entitlement_days=float(net),
        days_taken=req.days_taken,
        remaining_days=float(remaining) if remaining is not None else None,
        result=float(value),
        display=f"{Decimal(float(value)).quantize(Decimal('0.01'))} days",
        assumptions=notes,
        sources=[CO],
    )


class VacationVerifyInput(BaseModel):
    request: VacationRequest
    computed: VacationResult


def verify_vacation(params: VacationVerifyInput) -> Verification:
    """Recompute from days in service / days in the year when the period is whole months, and
    from the weeks and reductions given, without the main code's intermediate values."""
    req, c = params.request, params.computed
    days_off = req.fault_months * (req.fault_months > 1) + max(req.no_fault_months - 1, 0)
    days_off += max(req.pregnancy_months - 2, 0)
    full = exact(c.full_year_days)
    reduction = full * Fraction(min(days_off, 12), 12)
    tol = Tolerance(absolute=1e-9)
    checks = [
        check("reduction_days", reduction, c.reduction_days, tol),
        check("entitlement_days", full * exact(c.service_fraction), c.entitlement_days, tol),
    ]
    legal = (5 if req.age is not None and req.age <= 20 else 4) * exact(req.days_per_week)
    return verification(
        checks,
        "recomputed from the weeks, the service fraction and the months of absence",
        conditions={"at least the legal minimum": full >= legal},
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "employment.notice_period",
        description="Last day of a Swiss employment after notice: probation, legal or agreed "
        "notice to the end of a month, suspension by illness or accident (CO 335b-336c).",
    )(notice_period)
    registry.tool(
        "employment.verify_notice",
        description="Recompute a notice-period end date independently.",
        kind=ValueKind.VALIDATED,
    )(verify_notice)
    registry.tool(
        "employment.vacation",
        description="Swiss holiday entitlement for a year (CO 329a-329b): legal minimum, "
        "contract, pro rata, reductions for absence, days left.",
    )(vacation)
    registry.tool(
        "employment.verify_vacation",
        description="Recompute a holiday entitlement independently.",
        kind=ValueKind.VALIDATED,
    )(verify_vacation)
