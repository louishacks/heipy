"""Dated rule tables: values that change by law on known dates (tax rates, thresholds,
contribution rates), each period with its sources and the date the table was last checked.

A tool keeps its legal parameters in a `RuleTable` instead of hand-written date lookups:

    RATES = RuleTable(
        "Swiss VAT rates",
        checked_on=dt.date(2026, 12, 7),
        periods=[
            Period(dt.date(2018, 1, 1), dt.date(2023, 12, 31), {...}, sources=[LTVA]),
            Period(dt.date(2024, 1, 1), None, {...}, sources=[LTVA]),
        ],
    )
    rule = RATES.at(day)   # value, validity, sources (with the period), notes

The table refuses gaps it cannot answer, overlapping periods and unsorted periods, and adds
a note when the requested date is after the last check (a later change would not be known).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, Generic, TypeVar

from pydantic import BeforeValidator

from peritus.errors import ToolError
from peritus.result import Source

T = TypeVar("T")


def _lenient_date(value: Any) -> Any:
    """A year (2026 or "2026") -> 31 December; "2026-06" -> last day of the month;
    a date-time -> its date. Without this, Pydantic reads 2026 as a Unix timestamp."""
    if isinstance(value, bool):
        return value
    if isinstance(value, dt.datetime):
        return value.date()
    text = str(value).strip() if isinstance(value, int | str) else None
    if text is None:
        return value
    if len(text) == 4 and text.isdigit():
        return dt.date(int(text), 12, 31)
    if len(text) == 7 and text[4] == "-" and text[:4].isdigit() and text[5:].isdigit():
        y, m = int(text[:4]), int(text[5:])
        if 1 <= m <= 12:
            nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
            return nxt - dt.timedelta(days=1)
    if len(text) > 10 and text[10] in "T " and text[:4].isdigit():
        return text[:10]
    return value


# A date as models tend to write it: also a year, a year-month or a date-time.
LenientDate = Annotated[dt.date, BeforeValidator(_lenient_date)]

FEDLEX = "Swiss Confederation, Fedlex (Federal Chancellery)"
OFFICIAL_TEXT = "Official text, not protected by copyright (art. 5 URG/LDA)"


def fedlex(eli: str, sr: str, title: str, retrieved: dt.date, *, lang: str = "fr") -> Source:
    """Source for a text of the Swiss classified compilation, e.g.
    `fedlex("2009/615", "SR 641.20", "LTVA art. 25", dt.date(2026, 12, 7))`."""
    return Source(
        url=f"https://www.fedlex.admin.ch/eli/cc/{eli}/{lang}",
        institution=FEDLEX,
        dataset_id=sr,
        title=title,
        retrieved_at=dt.datetime.combine(retrieved, dt.time(), tzinfo=dt.UTC),
        licence=OFFICIAL_TEXT,
    )


@dataclass(frozen=True)
class Period(Generic[T]):
    start: dt.date
    end: dt.date | None  # inclusive; None = still in force
    value: T
    sources: Sequence[Source] = ()
    notes: Sequence[str] = ()

    def covers(self, day: dt.date) -> bool:
        return self.start <= day and (self.end is None or day <= self.end)

    @property
    def label(self) -> str:
        return f"{self.start} to {self.end}" if self.end else f"{self.start} onwards"


@dataclass(frozen=True)
class Rule(Generic[T]):
    """The answer of a table for one date."""

    value: T
    date: dt.date
    start: dt.date
    end: dt.date | None
    checked_on: dt.date
    sources: list[Source]
    notes: list[str] = field(default_factory=list)


class RuleTable(Generic[T]):
    def __init__(self, name: str, *, checked_on: dt.date, periods: Sequence[Period[T]]) -> None:
        if not periods:
            raise ValueError(f"{name}: a rule table needs at least one period")
        for p in periods:
            if p.end is not None and p.end < p.start:
                raise ValueError(f"{name}: period {p.label} ends before it starts")
        for a, b in zip(periods, periods[1:], strict=False):
            if a.end is None or b.start <= a.end:
                raise ValueError(f"{name}: periods {a.label} and {b.label} overlap or are unsorted")
        self.name = name
        self.checked_on = checked_on
        self.periods = tuple(periods)

    @property
    def first_day(self) -> dt.date:
        return self.periods[0].start

    def at(self, day: dt.date) -> Rule[T]:
        period = next((p for p in self.periods if p.covers(day)), None)
        if period is None:
            covered = ", ".join(p.label for p in self.periods)
            raise ToolError(f"No pinned {self.name} for {day} (covered: {covered}).")
        notes = list(period.notes)
        if day > self.checked_on:
            notes.append(
                f"The {self.name} were last checked on {self.checked_on}; "
                "a later change would not be known."
            )
        return Rule(
            value=period.value,
            date=day,
            start=period.start,
            end=period.end,
            checked_on=self.checked_on,
            sources=[
                s.model_copy(update={"period": s.period or period.label}) for s in period.sources
            ],
            notes=notes,
        )

    def for_year(self, year: int) -> Rule[T]:
        """The rule for a whole calendar year; refuses a year split across two periods."""
        first, last = self.at(dt.date(year, 1, 1)), self.at(dt.date(year, 12, 31))
        if first.start != last.start:
            raise ToolError(f"The {self.name} change during {year}; give a date instead.")
        return last  # its notes say whether the end of the year is after the last check
