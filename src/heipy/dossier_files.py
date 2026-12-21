"""Sort the files of a dropped folder or ZIP into client files (pre-review page).

The browser unpacks the ZIP or walks the folder. Excel and PDF files are turned into text
first (`open_file`, POST /prereview/read); then the browser sends, for each file, its path and
the first characters of its text. Python tells what each file is (trial balance, journal,
camt.053 statement, VAT return, AHV wage statement) from that start, reads the one figure
the checks need from a VAT return (figure 200) or a wage statement (total of the AHV wages),
and groups the files by client (the folder under the common root, type and year folders
left out) and year (from the path, else from the content). Nothing is kept.

A figure is read only from a line that names it and ends with one unambiguous amount;
otherwise the file is listed as not recognised and the person types the figure.
"""

from __future__ import annotations

import csv
import io
import re
from typing import Literal, get_args

from pydantic import BaseModel, Field

from heipy import documents
from heipy.tools import accounts as acc
from heipy.tools import audit

Kind = Literal["trial_balance", "journal", "bank_statement"]
KINDS: tuple[Kind, ...] = get_args(Kind)
MAX_FILES = 300
HEAD = 4000
YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")
CAMT = re.compile(r"camt\.053", re.IGNORECASE)
CAMT_YEAR = re.compile(r"<(?:\w+:)?(?:ToDtTm|DtTm|Dt)>\s*(20\d\d)-")
# Folders named after a kind of document or a year, not after a client ("01 Banque", "2026").
TYPE_FOLDER = re.compile(
    r"^[\d\s._-]*(?:(?:compta|buchhalt|contabil|account|bookkeep|banque|bank|banca|tva|mwst|iva|vat"
    r"|salaire|lohn|löhne|salari|payroll|wages|avs|ahv|bouclement|abschluss|chiusura|closing"
    r"|divers|varie|misc|exercice|geschäftsjahr|esercizio)\w*.*)?$",
    re.IGNORECASE,
)
VAT_WORDS = re.compile(r"\b(TVA|MWST|IVA|VAT)\b")
AHV_WORDS = re.compile(r"\b(AVS|AHV)\b")
WAGE_WORDS = re.compile(r"salaire|lohn|löhne|salari|wages", re.IGNORECASE)
NOT_WAGES = re.compile(r"cotis|beitr|beiträge|contribut|%", re.IGNORECASE)
TOTAL = re.compile(r"\btotal|summe|somme|masse", re.IGNORECASE)
FIGURE_200 = re.compile(r"(?<![\d'’.,])200(?![\d'’.,])")
AMOUNT_AT_END = re.compile(r"(\d{1,3}(?:['’]\d{3})+|\d+)(?:[.,](\d{2}))?\s*(?:CHF|Fr\.)?\s*$")
_DAY = r"(\d{1,2}\.\d{1,2}\.20\d\d)"
PERIOD = re.compile(_DAY + r"\s*(?:-|–|au|bis|al|to)\s*" + _DAY)


class FileHead(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    head: str = Field(max_length=HEAD, description="The first characters of the file.")


class SortRequest(BaseModel):
    files: list[FileHead] = Field(min_length=1, max_length=MAX_FILES)


class Figure(BaseModel):
    path: str
    amount: float
    period: str = Field(description="As written (01.01.2026 - 31.03.2026); empty when not found.")
    line: str = Field(description="The line of the document the amount comes from.")


class Group(BaseModel):
    client: str = Field(description="Client folder; empty when there is none.")
    year: int | None
    files: dict[Kind, str] = Field(description="Kind -> path of the file used.")
    extra: list[str] = Field(description="Files of a kind or period already taken (same group).")
    vat_returns: list[Figure] = Field(
        default_factory=list, description="Figure 200 of each VAT return, in period order."
    )
    ahv_wages: Figure | None = Field(default=None, description="Total of the AHV wage statement.")


class SortResult(BaseModel):
    groups: list[Group]
    unknown: list[str] = Field(description="Files that are none of the known kinds.")


def open_file(name: str, data: bytes) -> str:
    """The text of an Excel sheet (as CSV) or of a PDF's pages; other files as they are."""
    doc = documents.read_document(name, data)
    if doc.kind == "pdf":
        return "\n".join(doc.pages)
    return doc.table_text() or doc.text


def kind(path: str, head: str) -> Kind | None:
    if CAMT.search(head) or (path.lower().endswith(".xml") and "<Ntry" in head):
        return "bank_statement"
    lines = [x for x in head.splitlines() if x.strip()]
    if not lines or path.lower().endswith((".xml", ".pdf")):
        return None
    if _header(lines[0]) & audit.JOURNAL_NAMES["date"]:
        return "journal"
    balance = acc.NAMES["balance"] | acc.NAMES["debit"]
    for line in lines[: acc.HEADER_SEARCH_ROWS]:  # a title may come first
        header = _header(line)
        if header & acc.NAMES["account"] and (
            header & balance or any(acc.YEAR_COLUMN.search(h) for h in header)
        ):
            return "trial_balance"
    return None


def _header(line: str) -> set[str]:
    delimiter = max(";,\t", key=line.count)
    return {c.strip().lower() for c in next(csv.reader(io.StringIO(line), delimiter=delimiter))}


def _amount(line: str) -> float | None:
    """The amount that ends the line. "39 298 400.00" is refused: with spaces, a number before
    the amount (an article, a form figure) cannot be told from its thousands."""
    m = AMOUNT_AT_END.search(line)
    if m is None or re.search(r"[\d'’.,-]$", line[: m.start()]):
        return None
    if len(m.group(1)) == 3 and re.search(r"\d\s+$", line[: m.start()]):
        return None
    return float(re.sub(r"['’]", "", m.group(1)) + "." + (m.group(2) or "00"))


def _figure(path: str, text: str, lines: list[str]) -> Figure | None:
    found = [(a, x) for x in lines if (a := _amount(x)) is not None]
    if len({a for a, _ in found}) != 1:
        return None
    m = PERIOD.search(text)
    amount, line = found[0]
    return Figure(
        path=path, amount=amount, period=f"{m.group(1)} - {m.group(2)}" if m else "", line=line
    )


def vat_return(path: str, text: str) -> Figure | None:
    if not VAT_WORDS.search(text):
        return None
    lines = [x.strip() for x in text.splitlines()]
    hits = []
    for x in lines:
        m = FIGURE_200.search(x)
        if m and x[m.end() :].strip():  # an amount after the figure's number
            hits.append(x)
    return _figure(path, text, hits)


def ahv_statement(path: str, text: str) -> Figure | None:
    lines = [
        x.strip()
        for x in text.splitlines()
        if AHV_WORDS.search(x)
        and WAGE_WORDS.search(x)
        and TOTAL.search(x)
        and not NOT_WAGES.search(x)
    ]
    return _figure(path, text, lines)


def _year(path: str, head: str, k: str) -> int | None:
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
    if k in {"vat_return", "ahv_statement"}:
        p = PERIOD.search(head)
        return int(p.group(2)[-4:]) if p else None
    return None


def _end_of_period(f: Figure) -> tuple[int, ...]:
    day = f.period.rpartition(" ")[2]
    return tuple(int(x) for x in reversed(day.split("."))) if day else (9999,)


def sort(req: SortRequest) -> SortResult:
    known: list[tuple[list[str], str, FileHead, Figure | None]] = []
    unknown: list[str] = []
    for f in req.files:
        k: str | None = kind(f.path, f.head)
        figure = None
        if k is None and f.path.lower().endswith(".pdf"):
            if figure := vat_return(f.path, f.head):
                k = "vat_return"
            elif figure := ahv_statement(f.path, f.head):
                k = "ahv_statement"
        if k is None:
            unknown.append(f.path)
            continue
        folders = f.path.replace("\\", "/").strip("/").split("/")[:-1]
        known.append(([d for d in folders if not TYPE_FOLDER.match(d)], k, f, figure))

    dirs = [d for d, *_ in known]
    same = bool(dirs) and all(d == dirs[0] for d in dirs)
    root = 0
    while dirs and all(len(d) > root for d in dirs) and len({d[root] for d in dirs}) == 1:
        root += 1
    groups: dict[tuple[str, int | None], Group] = {}
    pending = []  # files whose year is unknown
    for d, k, f, figure in known:
        client = d[root] if len(d) > root else (d[-1] if same and d else "")
        year = _year(f.path, f.head, k)
        if year is None:
            pending.append((client, k, f.path, figure))
        else:
            _add(groups, client, year, k, f.path, figure)
    for client, k, path, figure in pending:
        years = [y for (c, y) in groups if c == client]
        _add(groups, client, years[0] if len(years) == 1 else None, k, path, figure)
    ordered = sorted(groups.values(), key=lambda g: (g.client.lower(), -(g.year or 0)))
    for g in ordered:
        g.vat_returns.sort(key=_end_of_period)
    return SortResult(groups=ordered, unknown=sorted(unknown))


def _add(groups: dict[tuple[str, int | None], Group], client: str, year: int | None, k: str,
         path: str, figure: Figure | None) -> None:  # fmt: skip
    g = groups.setdefault((client, year), Group(client=client, year=year, files={}, extra=[]))
    if k == "vat_return" and figure:
        if figure.period and any(v.period == figure.period for v in g.vat_returns):
            g.extra.append(path)
        else:
            g.vat_returns.append(figure)
    elif k == "ahv_statement" and figure:
        if g.ahv_wages is None:
            g.ahv_wages = figure
        else:
            g.extra.append(path)
    else:
        for known in KINDS:
            if k == known and k in g.files:
                g.extra.append(path)
            elif k == known:
                g.files[known] = path
