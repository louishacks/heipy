"""Sort the files of a dropped folder or ZIP into client files (pre-review page).

The browser unpacks the ZIP or walks the folder and sends, for each file, its path and its
first characters only. Python tells what each file is (trial balance, journal, camt.053
statement) from that start, and groups the files by client (the folder under the common
root) and year (from the path, else from the content). Nothing is kept.
"""

from __future__ import annotations

import csv
import io
import re
from typing import Literal

from pydantic import BaseModel, Field

from heipy.tools import accounts as acc
from heipy.tools import audit

Kind = Literal["trial_balance", "journal", "bank_statement"]
MAX_FILES = 300
HEAD = 4000
YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")
CAMT = re.compile(r"camt\.053", re.IGNORECASE)
CAMT_YEAR = re.compile(r"<(?:\w+:)?(?:ToDtTm|DtTm|Dt)>\s*(20\d\d)-")


class FileHead(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    head: str = Field(max_length=HEAD, description="The first characters of the file.")


class SortRequest(BaseModel):
    files: list[FileHead] = Field(min_length=1, max_length=MAX_FILES)


class Group(BaseModel):
    client: str = Field(description="Folder under the common root; empty when there is none.")
    year: int | None
    files: dict[Kind, str] = Field(description="Kind -> path of the file used.")
    extra: list[str] = Field(description="Files of a kind already taken (same group).")


class SortResult(BaseModel):
    groups: list[Group]
    unknown: list[str] = Field(description="Files that are none of the three kinds.")


def kind(path: str, head: str) -> Kind | None:
    if CAMT.search(head) or (path.lower().endswith(".xml") and "<Ntry" in head):
        return "bank_statement"
    lines = [x for x in head.splitlines() if x.strip()]
    if not lines or path.lower().endswith(".xml"):
        return None
    delimiter = max(";,\t", key=lines[0].count)
    header = {
        c.strip().lower() for c in next(csv.reader(io.StringIO(lines[0]), delimiter=delimiter))
    }
    if header & audit.JOURNAL_NAMES["date"]:
        return "journal"
    balance = acc.NAMES["balance"] | acc.NAMES["debit"]
    if header & acc.NAMES["account"] and (
        header & balance or any(acc.YEAR_COLUMN.search(h) for h in header)
    ):
        return "trial_balance"
    return None


def _year(path: str, head: str, k: Kind) -> int | None:
    found = YEAR.findall(path)
    if found:
        return int(found[-1])
    if k == "bank_statement":
        m = CAMT_YEAR.search(head)
        return int(m.group(1)) if m else None
    if k == "trial_balance":
        first = next((x for x in head.splitlines() if x.strip()), "")
        years = [int(y) for y in YEAR.findall(first)]
        return max(years) if years else None
    return None


def sort(req: SortRequest) -> SortResult:
    parts = [f.path.replace("\\", "/").strip("/").split("/") for f in req.files]
    dirs = [p[:-1] for p in parts]
    root = 0
    while dirs and all(len(d) > root for d in dirs) and len({d[root] for d in dirs}) == 1:
        root += 1
    groups: dict[tuple[str, int | None], Group] = {}
    pending: list[tuple[str, Kind, str]] = []  # files whose year is unknown
    unknown: list[str] = []
    for f, d in zip(req.files, dirs, strict=True):
        k = kind(f.path, f.head)
        if k is None:
            unknown.append(f.path)
            continue
        client = d[root] if len(d) > root else ""
        year = _year(f.path, f.head, k)
        if year is None:
            pending.append((client, k, f.path))
            continue
        _add(groups, client, year, k, f.path)
    for client, k, path in pending:
        years = [y for (c, y) in groups if c == client]
        _add(groups, client, years[0] if len(years) == 1 else None, k, path)
    ordered = sorted(groups.values(), key=lambda g: (g.client.lower(), -(g.year or 0)))
    return SortResult(groups=ordered, unknown=sorted(unknown))


def _add(groups: dict[tuple[str, int | None], Group], client: str, year: int | None, k: Kind,
         path: str) -> None:  # fmt: skip
    g = groups.setdefault((client, year), Group(client=client, year=year, files={}, extra=[]))
    if k in g.files:
        g.extra.append(path)
    else:
        g.files[k] = path
