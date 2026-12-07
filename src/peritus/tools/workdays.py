"""Swiss working days and cantonal public holidays.

Public holidays come from the `holidays` package (MIT licence), whose Swiss data lists the
public holidays of each canton as set by cantonal law. Customary days off (2 January in
Zurich, Christmas Eve afternoon...) are not public holidays there; they can be added as
`extra_holidays`. Working days are Monday to Friday minus public holidays.

Helpers for other modules: `public_holidays`, `is_working_day`, `add_working_days`,
`count_working_days`. Tools: `workdays.calculate` (count or add) and `workdays.verify`
(recounts day by day from the holiday list, independently of the main loop).
"""

from __future__ import annotations

import datetime as dt
from functools import cache
from importlib.metadata import version
from typing import Annotated, Literal

from holidays.countries.switzerland import Switzerland
from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.rules import LenientDate
from peritus.tools.registry import ToolRegistry
from peritus.verify import EXACT, Verification, check, verification

CANTONS = (
    "AG AI AR BE BL BS FR GE GL GR JU LU NE NW OW SG SH SO SZ TG TI UR VD VS ZG ZH".split()  # noqa: SIM905
)
Canton = Literal[
    "AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE",
    "NW", "OW", "SG", "SH", "SO", "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH",
]  # fmt: skip
MAX_SPAN_DAYS = 3660  # ten years

SOURCE = Source(
    url="https://github.com/vacanza/holidays",
    institution="holidays (Python package, MIT licence), Swiss cantonal public holidays",
    title=f"holidays {version('holidays')}: public holidays of the 26 cantons",
    licence="MIT",
)


@cache
def _calendar(canton: str, year: int) -> dict[dt.date, str]:
    if canton not in CANTONS:
        raise ToolError(f"Unknown canton {canton!r}; use a two-letter code such as VD or ZH.")
    days = Switzerland(subdiv=canton, years=year, language="en_US")  # type: ignore[no-untyped-call]
    return {d: str(name) for d, name in days.items()}


def public_holidays(canton: str, year: int) -> dict[dt.date, str]:
    """Public holidays of a canton in a year: date -> English name."""
    return dict(_calendar(canton, year))


def is_working_day(day: dt.date, canton: str, extra: frozenset[dt.date] = frozenset()) -> bool:
    return day.weekday() < 5 and day not in _calendar(canton, day.year) and day not in extra


def count_working_days(
    start: dt.date, end: dt.date, canton: str, extra: frozenset[dt.date] = frozenset()
) -> int:
    """Working days from `start` to `end`, both included."""
    if end < start:
        raise ToolError(f"The end {end} is before the start {start}.")
    if (end - start).days > MAX_SPAN_DAYS:
        raise ToolError("At most ten years can be counted at once.")
    return sum(
        is_working_day(start + dt.timedelta(days=i), canton, extra)
        for i in range((end - start).days + 1)
    )


def add_working_days(
    start: dt.date, n: int, canton: str, extra: frozenset[dt.date] = frozenset()
) -> dt.date:
    """The n-th working day after `start` (n > 0) or before it (n < 0); n = 0 gives the first
    working day on or after `start`."""
    step = 1 if n >= 0 else -1
    day, left = start, abs(n)
    if n == 0:
        while not is_working_day(day, canton, extra):
            day += dt.timedelta(days=1)
        return day
    while left:
        day += dt.timedelta(days=step)
        if is_working_day(day, canton, extra):
            left -= 1
    return day


# --------------------------------------------------------------------------- tools


class DayOff(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: LenientDate


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    canton: Canton = Field(description="Two-letter canton code, e.g. VD, ZH, TI.")
    extra_holidays: list[DayOff] = Field(
        default_factory=list,
        max_length=50,
        description="Other days off to skip (company or customary holidays).",
    )


class CountInput(_Input):
    """Working days between two dates, both included."""

    operation: Literal["count"]
    start: LenientDate
    end: LenientDate

    @model_validator(mode="after")
    def _ordered(self) -> CountInput:
        if self.end < self.start:
            raise ValueError("end must not be before start")
        if (self.end - self.start).days > MAX_SPAN_DAYS:
            raise ValueError("at most ten years")
        return self


class AddInput(_Input):
    """The date a number of working days after (or before) a start date."""

    operation: Literal["add"]
    start: LenientDate
    days: Annotated[int, Field(ge=-2500, le=2500)] = Field(
        description="Working days to add (negative: count back)."
    )


WorkdaysRequest = Annotated[CountInput | AddInput, Field(discriminator="operation")]


class CalculateInput(RootModel[WorkdaysRequest]):
    """Count working days, or add working days to a date."""


class Holiday(BaseModel):
    date: dt.date
    name: str
    weekday: str


class WorkdaysResult(BaseModel):
    operation: str
    canton: str
    start: dt.date
    end: dt.date
    working_days: int = Field(description="Working days from start to end, both included.")
    calendar_days: int
    holidays_on_weekdays: list[Holiday]
    holidays_on_weekends: list[Holiday]
    end_yyyymmdd: int = Field(description="End date as a number YYYYMMDD.")
    result: int | str = Field(description="count: working days; add: the end date.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _span_holidays(start: dt.date, end: dt.date, canton: str) -> list[tuple[dt.date, str]]:
    found = []
    for year in range(start.year, end.year + 1):
        found += [(d, n) for d, n in _calendar(canton, year).items() if start <= d <= end]
    return sorted(found)


def calculate(params: CalculateInput) -> WorkdaysResult:
    req = params.root
    extra = frozenset(x.date for x in req.extra_holidays)
    if isinstance(req, CountInput):
        start, end = req.start, req.end
        n = count_working_days(start, end, req.canton, extra)
        result: int | str = n
        shown = f"{n} working days"
    else:
        end = add_working_days(req.start, req.days, req.canton, extra)
        start = req.start
        if end < start:
            start, end = end, start
        n = count_working_days(start, end, req.canton, extra)
        result = end.isoformat() if req.days >= 0 else start.isoformat()
        shown = f"{result} ({req.days:+d} working days from {req.start})"
    spans = _span_holidays(start, end, req.canton)
    week = [Holiday(date=d, name=x, weekday=f"{d:%A}") for d, x in spans if d.weekday() < 5]
    weekend = [Holiday(date=d, name=x, weekday=f"{d:%A}") for d, x in spans if d.weekday() >= 5]
    notes = [
        f"Public holidays of canton {req.canton} by cantonal law; working days are Monday to "
        "Friday. Customary days off and company holidays are not included unless given.",
        "Some public holidays apply only in part of a canton or only for some employers; "
        "check the employment contract or the collective agreement.",
    ]
    if extra:
        notes.append(f"{len(extra)} extra day(s) off given were skipped.")
    target = end if isinstance(req, CountInput) or req.days >= 0 else start
    return WorkdaysResult(
        operation=req.operation,
        canton=req.canton,
        start=start,
        end=end,
        working_days=n,
        calendar_days=(end - start).days + 1,
        holidays_on_weekdays=week,
        holidays_on_weekends=weekend,
        end_yyyymmdd=target.year * 10000 + target.month * 100 + target.day,
        result=result,
        display=shown,
        assumptions=notes,
        sources=[SOURCE],
    )


class VerifyInput(BaseModel):
    request: WorkdaysRequest
    computed: WorkdaysResult


def verify(params: VerifyInput) -> Verification:
    """Recount: calendar days minus weekend days (by arithmetic on whole weeks) minus the
    listed weekday holidays and extra days."""
    req, c = params.request, params.computed
    total = (c.end - c.start).days + 1
    weeks, rest = divmod(total, 7)
    weekend = weeks * 2 + sum(
        (c.start + dt.timedelta(days=weeks * 7 + i)).weekday() >= 5 for i in range(rest)
    )
    listed = {h.date for h in c.holidays_on_weekdays}
    days_off = frozenset(x.date for x in req.extra_holidays)
    extra = {d for d in days_off if c.start <= d <= c.end and d.weekday() < 5}
    expected = total - weekend - len(listed | extra)
    conditions = {}
    if isinstance(req, AddInput) and req.days != 0:
        # the target is itself a working day and exactly |days| working days are crossed
        conditions["target is a working day"] = is_working_day(
            c.end if req.days > 0 else c.start, req.canton, days_off
        )
        start_counts = is_working_day(req.start, req.canton, days_off)
        conditions["working days crossed"] = c.working_days == abs(req.days) + start_counts
    return verification(
        [check("working_days", expected, c.working_days, EXACT)],
        "weekday arithmetic on whole weeks and the holiday list",
        conditions=conditions,
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "workdays.calculate",
        description="Count Swiss working days between two dates in a canton, or add working "
        "days to a date, skipping weekends and cantonal public holidays.",
    )(calculate)
    registry.tool(
        "workdays.verify",
        description="Recount a workdays.calculate result independently.",
        kind=ValueKind.VALIDATED,
    )(verify)
