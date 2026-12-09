"""Summary of an accounting or bank export (CSV): totals per month and per category.

One row per booking with a date and an amount (positive in, negative out), or a debit and
a credit column. Sums use decimals, never floats. The columns are found by name in four
languages, or given explicitly. Nothing is classified by a model.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal, InvalidOperation
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from peritus.errors import ToolError
from peritus.result import ValueKind
from peritus.tools.data import (
    MAX_TEXT,
    MISSING,
    _clean_number,
    _decimal_style,
    _sniff_delimiter,
    _to_date,
)
from peritus.tools.money import display
from peritus.tools.registry import ToolRegistry
from peritus.verify import EXACT, HALF_CENTIME, Verification, check, verification

TOP = 15
NAMES = {
    "date": {"date", "datum", "data", "booking date", "date comptable", "buchungsdatum",
             "valuta", "value date", "date valeur", "data contabile"},
    "amount": {"amount", "montant", "betrag", "importo", "total", "chf", "amount chf",
               "montant chf", "betrag chf"},
    "debit": {"debit", "débit", "soll", "belastung", "addebito", "dare"},
    "credit": {"credit", "crédit", "haben", "gutschrift", "accredito", "avere"},
    "category": {"category", "catégorie", "categorie", "kategorie", "categoria", "account",
                 "compte", "konto", "conto"},
}  # fmt: skip


class LedgerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)] = Field(
        description="The CSV export."
    )
    date_column: str | None = None
    amount_column: str | None = None
    debit_column: str | None = None
    credit_column: str | None = None
    category_column: str | None = None


class LedgerMonth(BaseModel):
    month: str
    inflows: float
    outflows: float
    net: float
    bookings: int


class LedgerCategory(BaseModel):
    category: str
    total: float
    bookings: int


class LedgerResult(BaseModel):
    columns: dict[str, str]
    bookings: int
    skipped_rows: int
    first_date: str
    last_date: str
    months: list[LedgerMonth]
    categories: list[LedgerCategory] = Field(description=f"Largest {TOP} by absolute total.")
    total_inflows: float
    total_outflows: float
    net: float
    result: float = Field(description="Net of all bookings.")
    display: str
    assumptions: list[str]


def _norm(name: str) -> str:
    return " ".join(name.strip().lower().replace("_", " ").split())


def _find(header: list[str], role: str, given: str | None) -> int | None:
    if given is not None:
        if given not in header:
            raise ToolError(f"Column '{given}' not found; columns: {', '.join(header)}")
        return header.index(given)
    hits = [i for i, h in enumerate(header) if _norm(h) in NAMES[role]]
    return hits[0] if hits else None


def _amount(raw: str, decimal: str) -> Decimal | None:
    v = _clean_number(raw)
    if v.lower() in MISSING:
        return None
    v = v.replace(".", "").replace(",", ".") if decimal == "," else v.replace(",", "")
    try:
        return Decimal(v)
    except InvalidOperation:
        return None


def _rows(req: LedgerRequest) -> tuple[list[str], list[list[str]], str]:
    delimiter = _sniff_delimiter(req.text[:20_000])
    reader = csv.reader(io.StringIO(req.text), delimiter=delimiter)
    header = [h.strip() for h in next(reader, [])]
    rows = [(r + [""] * len(header))[: len(header)] for r in reader if any(c.strip() for c in r)]
    if not header or not rows:
        raise ToolError("The CSV has no bookings")
    return header, rows, delimiter


def _bookings(req: LedgerRequest) -> tuple[dict[str, str], list[tuple[str, Decimal, str]], int]:
    """(columns used, [(yyyy-mm-dd, signed amount, category)], skipped rows)."""
    header, rows, delimiter = _rows(req)
    d = _find(header, "date", req.date_column)
    a = _find(header, "amount", req.amount_column)
    dr = _find(header, "debit", req.debit_column)
    cr = _find(header, "credit", req.credit_column)
    c = _find(header, "category", req.category_column)
    if a is not None and dr is not None and cr is not None and a in (dr, cr):
        # The amount column named is the debit or the credit column: with both columns
        # there, the movement is credit - debit (one column alone would count one side).
        a = None
    if d is None:
        raise ToolError(f"No date column found; give date_column ({', '.join(header)})")
    if a is None and (dr is None or cr is None):
        raise ToolError("No amount column (or debit and credit columns) found; give it")
    money_cols = [a] if a is not None else [dr, cr]
    decimal = _decimal_style([r[i] for r in rows for i in money_cols if i is not None], delimiter)
    out, skipped = [], 0
    for r in rows:
        day = _to_date(r[d])
        if a is not None:
            value = _amount(r[a], decimal)
        else:
            assert dr is not None and cr is not None
            debit, credit = _amount(r[dr], decimal), _amount(r[cr], decimal)
            value = (
                None
                if debit is None and credit is None
                else ((credit or Decimal(0)) - (debit or Decimal(0)))
            )
        if day is None or value is None:
            skipped += 1
            continue
        out.append((day.isoformat(), value, r[c].strip() if c is not None else ""))
    if not out:
        raise ToolError("No row has both a date and an amount")
    used = {"date": header[d]}
    if a is not None:
        used["amount"] = header[a]
    else:
        used |= {"debit": header[dr], "credit": header[cr]}  # type: ignore[index]
    if c is not None:
        used["category"] = header[c]
    return used, out, skipped


def summary(params: LedgerRequest) -> LedgerResult:
    used, bookings, skipped = _bookings(params)
    m_in: dict[str, Decimal] = {}
    m_out: dict[str, Decimal] = {}
    m_n: dict[str, int] = {}
    c_sum: dict[str, Decimal] = {}
    c_n: dict[str, int] = {}
    for day, value, cat in bookings:
        k = day[:7]
        m_in.setdefault(k, Decimal(0))
        m_out.setdefault(k, Decimal(0))
        if value > 0:
            m_in[k] += value
        else:
            m_out[k] -= value
        m_n[k] = m_n.get(k, 0) + 1
        if "category" in used:
            name = cat or "(none)"
            c_sum[name] = c_sum.get(name, Decimal(0)) + value
            c_n[name] = c_n.get(name, 0) + 1
    rows = [
        LedgerMonth(month=k, inflows=float(m_in[k]), outflows=float(m_out[k]),
                    net=float(m_in[k] - m_out[k]), bookings=m_n[k])
        for k in sorted(m_n)
    ]  # fmt: skip
    top = sorted(c_sum, key=lambda k: (-abs(c_sum[k]), k))[:TOP]
    inflow = sum((v for _, v, _ in bookings if v > 0), Decimal(0))
    outflow = -sum((v for _, v, _ in bookings if v < 0), Decimal(0))
    dates = sorted(day for day, _, _ in bookings)
    net = inflow - outflow
    notes = [
        f"Columns used: {', '.join(f'{k} = {v!r}' for k, v in used.items())}.",
        "Positive amounts are inflows, negative amounts outflows"
        + (" (credit minus debit)." if "debit" in used else "."),
        "Transfers between own accounts are counted like any booking.",
    ]
    if skipped:
        notes.append(f"{skipped} row(s) without a readable date or amount were left out.")
    return LedgerResult(
        columns=used,
        bookings=len(bookings),
        skipped_rows=skipped,
        first_date=dates[0],
        last_date=dates[-1],
        months=rows,
        categories=[
            LedgerCategory(category=k, total=float(c_sum[k]), bookings=c_n[k]) for k in top
        ],
        total_inflows=float(inflow),
        total_outflows=float(outflow),
        net=float(net),
        result=float(net),
        display=f"{len(bookings)} bookings, {len(rows)} months: in {display(float(inflow))}, "
        f"out {display(float(outflow))}, net {display(float(net))}",
        assumptions=notes,
    )


class LedgerVerifyInput(BaseModel):
    request: LedgerRequest
    computed: LedgerResult


def verify(params: LedgerVerifyInput) -> Verification:
    """The monthly lines add up to the totals, and the totals to every booking read again."""
    c = params.computed
    _, bookings, skipped = _bookings(params.request)
    all_net = sum((v for _, v, _ in bookings), Decimal(0))
    month_net = sum((Decimal(str(m.net)) for m in c.months), Decimal(0))
    month_count = sum(m.bookings for m in c.months)
    return verification(
        [
            check("net", all_net, c.net, HALF_CENTIME),
            check("months_net", all_net, month_net, HALF_CENTIME),
            check("bookings", len(bookings), month_count, EXACT),
            check("skipped_rows", skipped, c.skipped_rows, EXACT),
        ],
        "bookings read again and summed with decimals; monthly lines added up",
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "ledger.summary",
        description="Totals per month and per category of an accounting or bank CSV export.",
    )(summary)
    registry.tool(
        "ledger.verify",
        description="Recount a ledger summary.",
        kind=ValueKind.VALIDATED,
    )(verify)
