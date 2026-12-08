"""Deadlines exported to a calendar file (iCalendar, RFC 5545).

Skills and tools return dates (VAT returns, AHV payments, notice periods); `to_ics()` turns a
list of `Deadline` into a `.ics` file that Outlook, Apple Calendar and Google Calendar import:
one all-day event per deadline, with reminders a number of days before.

The file is plain text written by Python. UIDs are derived from the calendar name, the title
and the date, so importing the same export twice updates the events instead of duplicating
them. Nothing here computes a deadline: the dates come from the tools that own the rules.
"""

from __future__ import annotations

import datetime as dt
import hashlib

from pydantic import BaseModel, Field, field_validator

PRODID = "-//Peritus//Deadlines//EN"
MAX_DEADLINES = 200


class Deadline(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    date: dt.date
    description: str | None = Field(default=None, max_length=2000)
    source_url: str | None = Field(default=None, max_length=500)  # rule or law behind the date
    reminders_days: list[int] = Field(default_factory=lambda: [7, 1], max_length=5)

    @field_validator("reminders_days")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        if any(d < 0 or d > 365 for d in v):
            raise ValueError("reminders are between 0 and 365 days before the deadline")
        return sorted(set(v), reverse=True)

    @field_validator("source_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith("https://"):
            raise ValueError("source_url must be an https URL")
        if v is not None and any(ch.isspace() or not ch.isprintable() for ch in v):
            raise ValueError("source_url must not contain spaces or control characters")
        return v


def _escape(text: str) -> str:
    # Any line break (CRLF, CR, LF, Unicode separators) becomes the escaped "\n" of RFC 5545,
    # and other control characters are dropped: a value can never start a new property.
    text = "\n".join(text.splitlines())
    text = "".join(ch for ch in text if ch == "\n" or ch == "\t" or ch.isprintable())
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Lines longer than 75 octets continue on the next line after a space (RFC 5545 3.1),
    without splitting a UTF-8 character."""
    out, current, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > 75:
            out.append(current)
            current, size = " ", 1
        current += ch
        size += n
    out.append(current)
    return "\r\n".join(out)


def _uid(calendar: str, d: Deadline) -> str:
    digest = hashlib.sha256(f"{calendar}|{d.title}|{d.date.isoformat()}".encode()).hexdigest()
    return f"{digest[:24]}@peritus"


def to_ics(
    deadlines: list[Deadline],
    *,
    calendar: str = "Peritus",
    stamp: dt.datetime | None = None,
) -> str:
    """The calendar as text, with CRLF line endings."""
    if len(deadlines) > MAX_DEADLINES:
        raise ValueError(f"At most {MAX_DEADLINES} deadlines per calendar")
    stamp = (stamp or dt.datetime.now(dt.UTC)).astimezone(dt.UTC)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(calendar)}",
    ]
    for d in sorted(deadlines, key=lambda x: (x.date, x.title)):
        description = "\n\n".join(x for x in (d.description, d.source_url) if x)
        lines += [
            "BEGIN:VEVENT",
            f"UID:{_uid(calendar, d)}",
            f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}",
            f"DTSTART;VALUE=DATE:{d.date:%Y%m%d}",
            f"DTEND;VALUE=DATE:{d.date + dt.timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_escape(d.title)}",
            "TRANSP:TRANSPARENT",
        ]
        if description:
            lines.append(f"DESCRIPTION:{_escape(description)}")
        if d.source_url:
            lines.append(f"URL:{d.source_url}")
        for days in d.reminders_days:
            lines += [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{_escape(d.title)}",
                # Relative to the start of the all-day event (midnight): 9:00 on the day.
                f"TRIGGER:-PT{days * 24 - 9}H" if days else "TRIGGER:PT9H",
                "END:VALARM",
            ]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
