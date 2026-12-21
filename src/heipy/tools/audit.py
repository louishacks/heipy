"""Audit procedures of an accounting firm on a client's exports: analytical review of a
trial balance, tests of a journal export and a monetary unit sample.

None of these says whether the accounts are right: they point at what the auditor looks
at. The thresholds come from the auditor (materiality is a judgement, never assumed).

- Analytical review: ratios of both years (current ratio, equity ratio, gross and net
  margin, personnel expenses, days of sales outstanding on 365 days) and the accounts whose
  change against the prior year reaches the threshold given.
- Journal tests: duplicates (same date, account, amount and text), round amounts, entries on
  a Saturday or Sunday, entries after the year end, gaps in numeric voucher numbers, amounts
  just below an approval limit, and the first digits against Benford's law with the mean
  absolute deviation and Nigrini's conformity ranges for first digits (0.006, 0.012, 0.015;
  M. Nigrini, Benford's Law, Wiley 2012).
- Sample: monetary unit sampling with no expected error, n = book value x confidence factor
  / tolerable misstatement (Poisson factors 2.31 at 90 %, 3.00 at 95 %), items drawn by a
  seeded systematic selection so that the same seed gives the same sample.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import math
import random
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from heipy.errors import ToolError
from heipy.result import Source, ValueKind
from heipy.tools.accounts import TrialBalanceRequest, _figures, _norm, read
from heipy.tools.data import MAX_TEXT, _decimal_style, _sniff_delimiter
from heipy.tools.ledger import _amount
from heipy.tools.money import display, money
from heipy.tools.registry import ToolRegistry
from heipy.units import RATIO
from heipy.verify import EXACT, HALF_CENTIME, Tolerance, Verification, check, exact, verification

Amount = Annotated[float, Field(ge=0, le=1e12)]
METHOD = Source(
    url="https://doi.org/10.1002/9781119203094",
    institution="M. J. Nigrini, Benford's Law (Wiley, 2012)",
    title="Mean absolute deviation and conformity ranges for first digits",
    units="share of entries",
)
MAX_ENTRIES = 200_000
MAX_EXAMPLES = 10

# --------------------------------------------------------------------------- analytical


class AnalyticalRequest(TrialBalanceRequest):
    threshold: Annotated[float, Field(gt=0, le=1e12)] = Field(
        description="Change in CHF from which an account is listed (from the materiality)."
    )
    threshold_share: Annotated[float, Field(ge=0, le=100, json_schema_extra=RATIO)] | None = Field(
        default=None, description="Also needed: change as a share of the prior balance."
    )


class Ratios(BaseModel):
    current_ratio: float | None = None
    equity_ratio: float | None = Field(default=None, json_schema_extra=RATIO)
    gross_margin: float | None = Field(default=None, json_schema_extra=RATIO)
    net_margin: float | None = Field(default=None, json_schema_extra=RATIO)
    personnel_ratio: float | None = Field(default=None, json_schema_extra=RATIO)
    days_sales_outstanding: float | None = None


class Variation(BaseModel):
    account: str
    label: str
    prior: float
    balance: float
    change: float
    share: float | None = Field(default=None, json_schema_extra=RATIO)


class AnalyticalResult(BaseModel):
    ratios: Ratios
    prior_ratios: Ratios
    variations: list[Variation]
    result: int = Field(description="Accounts listed.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _ratio(a: Fraction, b: Fraction) -> float | None:
    return float(a / b) if b else None


def _ratios(accounts: list, attr: str) -> Ratios:  # type: ignore[type-arg]
    f = _figures(accounts, attr)

    def total(lo: int, hi: int, digits: int) -> Fraction:
        return sum(
            (exact(getattr(a, attr) or 0) for a in accounts if lo <= int(a.account[:digits]) <= hi),
            Fraction(0),
        )

    revenue = exact(f.net_revenue)
    return Ratios(
        current_ratio=_ratio(exact(f.current_assets), exact(f.short_term_liabilities)),
        equity_ratio=_ratio(exact(f.equity), exact(f.total_assets)),
        gross_margin=_ratio(exact(f.gross_profit), revenue),
        net_margin=_ratio(exact(f.profit), revenue),
        personnel_ratio=_ratio(total(50, 59, 2), revenue),
        days_sales_outstanding=_ratio(total(110, 113, 3) * 365, revenue),
    )


def analytical_review(params: AnalyticalRequest) -> AnalyticalResult:
    p = params
    r = read(p)
    if not r.has_prior:
        raise ToolError("The analytical review needs a prior-year column")
    rows = []
    for a in r.accounts:
        prior = exact(a.prior or 0)
        change = exact(a.balance) - prior
        share = abs(change / prior) if prior else None
        if abs(change) < exact(p.threshold):
            continue
        if p.threshold_share is not None and share is not None and share < exact(p.threshold_share):
            continue
        rows.append(Variation(account=a.account, label=a.label, prior=a.prior or 0,
                              balance=a.balance, change=money(Decimal(change.numerator) / Decimal(change.denominator)),
                              share=float(share) if share is not None else None))  # fmt: skip
    rows.sort(key=lambda v: -abs(v.change))
    notes = [
        f"Accounts listed when the change reaches {display(p.threshold)}"
        + (
            f" and {p.threshold_share * 100:g} % of the prior balance."
            if p.threshold_share
            else "."
        ),
        "Days of sales outstanding: trade receivables (110 to 113) x 365 / net revenue.",
        "A ratio or a change is a pointer for the audit, not a finding.",
    ]
    return AnalyticalResult(
        ratios=_ratios(r.accounts, "balance"),
        prior_ratios=_ratios(r.accounts, "prior"),
        variations=rows,
        result=len(rows),
        display=f"{len(rows)} account(s) changed by at least {display(p.threshold)}",
        assumptions=notes,
        sources=[],
    )


class AnalyticalVerifyInput(BaseModel):
    request: AnalyticalRequest
    computed: AnalyticalResult


def verify_analytical_review(params: AnalyticalVerifyInput) -> Verification:
    """Each change recomputed from the export, and the count of listed accounts."""
    r = read(params.request)
    by = {a.account: a for a in r.accounts}
    checks = [
        check(v.account, exact(by[v.account].balance) - exact(by[v.account].prior or 0),
              v.change, HALF_CENTIME)
        for v in params.computed.variations[:50]
    ]  # fmt: skip
    t = exact(params.request.threshold)
    big = [a for a in r.accounts if abs(exact(a.balance) - exact(a.prior or 0)) >= t]
    if params.request.threshold_share is None:
        checks.append(check("result", len(big), params.computed.result, EXACT))
    return verification(checks, "changes recomputed from the export")


# --------------------------------------------------------------------------- journal

JOURNAL_NAMES: dict[str, set[str]] = {
    "date": {"datum", "buchungsdatum", "date", "date comptable", "data", "data registrazione",
             "booking date", "posting date"},
    "account": {"konto", "kontonummer", "kto", "compte", "no compte", "conto", "account",
                "account number", "soll konto", "konto soll"},
    "amount": {"betrag", "betrag chf", "montant", "montant chf", "importo", "importo chf",
               "amount", "amount chf"},
    "debit": {"soll", "débit", "debit", "dare"},
    "credit": {"haben", "crédit", "credit", "avere"},
    "text": {"text", "buchungstext", "beschreibung", "libellé", "libelle", "texte",
             "descrizione", "testo", "description"},
    "voucher": {"beleg", "belegnummer", "beleg nr", "belegnr", "pièce", "piece", "no pièce",
                "n° pièce", "justificatif", "giustificativo", "documento", "voucher",
                "document", "reference", "référence", "referenz"},
}  # fmt: skip
# One row per entry, a debit and a credit account (Bexio, Abacus...). "Soll" and "Haben" next
# to an amount column are accounts too, when no column names a single account.
DEBIT_ACCOUNT = {"soll konto", "konto soll", "sollkonto", "soll-konto", "compte débit",
                 "compte debit", "débit compte", "conto dare", "debit account"}  # fmt: skip
CREDIT_ACCOUNT = {"haben konto", "konto haben", "habenkonto", "haben-konto", "compte crédit",
                  "compte credit", "crédit compte", "conto avere", "credit account"}  # fmt: skip
DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y")
# Nigrini (2012), first digits: close, acceptable, marginal conformity; above: none.
NIGRINI = ((0.006, "close"), (0.012, "acceptable"), (0.015, "marginal"))


class JournalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)] = Field(
        description="The journal export (CSV): one row per entry line."
    )
    date_column: str | None = None
    account_column: str | None = None
    amount_column: str | None = None
    text_column: str | None = None
    voucher_column: str | None = None
    year_end: dt.date | None = Field(default=None, description="Last day of the year audited.")
    round_unit: Annotated[float, Field(gt=0, le=1e9)] = Field(
        default=1000, description="An amount that is a multiple of this is round."
    )
    approval_limit: Amount | None = Field(
        default=None, description="Approval limit: amounts in the 10 % just below are listed."
    )


class Entry(BaseModel):
    row: int = Field(description="Row number in the export (header = 1).")
    date: dt.date | None
    account: str
    amount: float
    text: str
    voucher: str


class Test(BaseModel):
    test: str
    count: int
    examples: list[Entry]


class Benford(BaseModel):
    entries: int
    observed: list[float] = Field(description="Share of first digits 1 to 9.")
    expected: list[float]
    mad: float = Field(description="Mean absolute deviation.")
    conformity: str


class JournalResult(BaseModel):
    entries: int
    tests: list[Test]
    benford: Benford | None
    result: int = Field(description="Entries flagged by at least one test.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _date(text: str) -> dt.date | None:
    text = text.strip()[:10]
    for f in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, f).date()
        except ValueError:
            continue
    return None


def _journal_columns(header: list[str], p: JournalRequest) -> dict[str, int]:
    given = {"date": p.date_column, "account": p.account_column, "amount": p.amount_column,
             "text": p.text_column, "voucher": p.voucher_column}  # fmt: skip
    found: dict[str, int] = {}
    for role, name in given.items():
        if name is not None:
            if name not in header:
                raise ToolError(f"Column '{name}' not found; columns: {', '.join(header)}")
            found[role] = header.index(name)
    norm = [_norm(h) for h in header]
    if "account" not in found:
        pair = [next((i for i, h in enumerate(norm) if h in names), None)
                for names in (DEBIT_ACCOUNT, CREDIT_ACCOUNT)]  # fmt: skip
        if pair[0] is not None and pair[1] is not None:
            found["debit_account"], found["credit_account"] = pair[0], pair[1]
    for role, names in JOURNAL_NAMES.items():
        if role == "account" and "debit_account" in found:
            continue
        if role not in found:
            hits = [i for i, h in enumerate(norm) if h in names and i not in found.values()]
            if hits:
                found[role] = hits[0]
    if "amount" not in found and not ("debit" in found and "credit" in found):
        raise ToolError("No amount column (or debit and credit columns) found; give it")
    if {"amount", "debit", "credit"} <= found.keys() and not {
        "account",
        "debit_account",
    } & found.keys():
        found["debit_account"], found["credit_account"] = found.pop("debit"), found.pop("credit")
    if "date" not in found:
        raise ToolError(f"No date column found; give date_column ({', '.join(header)})")
    return found


def read_journal(p: JournalRequest) -> list[Entry]:
    delimiter = _sniff_delimiter(p.text[:20_000])
    rows = list(csv.reader(io.StringIO(p.text.strip()), delimiter=delimiter))
    if len(rows) < 2:
        raise ToolError("The journal has no rows")
    header = [h.strip() for h in rows[0]]
    col = _journal_columns(header, p)
    body = [(i + 2, (r + [""] * len(header))[: len(header)]) for i, r in enumerate(rows[1:])
            if any(c.strip() for c in r)]  # fmt: skip
    if len(body) > MAX_ENTRIES:
        raise ToolError(f"At most {MAX_ENTRIES} journal lines")
    money_cols = [col[k] for k in ("amount", "debit", "credit") if k in col]
    style = _decimal_style([r[i] for _, r in body for i in money_cols], delimiter)
    out = []
    for n, r in body:
        if "amount" in col:
            value = _amount(r[col["amount"]], style)
        else:
            d, c = _amount(r[col["debit"]], style), _amount(r[col["credit"]], style)
            value = None if d is None and c is None else (d or Decimal(0)) - (c or Decimal(0))
        if value is None:
            continue
        if "debit_account" in col:
            sides = [(r[col["debit_account"]].strip(), value),
                     (r[col["credit_account"]].strip(), -value)]  # fmt: skip
            sides = [(a, v) for a, v in sides if a]
        else:
            sides = [(r[col["account"]].strip() if "account" in col else "", value)]
        out += [Entry(
            row=n, date=_date(r[col["date"]]), amount=float(v), account=a,
            text=r[col["text"]].strip() if "text" in col else "",
            voucher=r[col["voucher"]].strip() if "voucher" in col else "",
        ) for a, v in sides]  # fmt: skip
    if not out:
        raise ToolError("No row has an amount")
    return out


def _first_digit(x: float) -> int | None:
    x = abs(x)
    if x < 10:
        return None
    return int(f"{x:e}"[0])


def benford(entries: list[Entry]) -> Benford | None:
    digits = [d for e in entries if (d := _first_digit(e.amount)) is not None]
    if not digits:
        return None
    counts = Counter(digits)
    n = len(digits)
    observed = [counts.get(d, 0) / n for d in range(1, 10)]
    expected = [math.log10(1 + 1 / d) for d in range(1, 10)]
    mad = sum(abs(o - e) for o, e in zip(observed, expected, strict=True)) / 9
    conformity = next((name for limit, name in NIGRINI if mad <= limit), "nonconformity")
    return Benford(entries=n, observed=observed, expected=expected, mad=mad,
                   conformity=conformity)  # fmt: skip


def journal_tests(params: JournalRequest) -> JournalResult:
    p = params
    entries = read_journal(p)
    groups: dict[tuple[object, ...], list[Entry]] = defaultdict(list)
    for e in entries:
        groups[(e.date, e.account, e.amount, e.text.lower())].append(e)
    unit = exact(p.round_unit)
    found: dict[str, list[Entry]] = {
        "duplicates": [e for g in groups.values() if len(g) > 1 for e in g],
        "round_amounts": [e for e in entries
                          if abs(exact(e.amount)) >= unit and exact(e.amount) % unit == 0],
        "weekend": [e for e in entries if e.date and e.date.weekday() >= 5],
        "no_date": [e for e in entries if e.date is None],
    }  # fmt: skip
    if p.year_end:
        found["after_year_end"] = [e for e in entries if e.date and e.date > p.year_end]
    if p.approval_limit:
        low = exact(p.approval_limit) * Fraction(9, 10)
        found["below_approval_limit"] = [
            e for e in entries if low <= abs(exact(e.amount)) < exact(p.approval_limit)
        ]
    numbers = sorted({int(e.voucher) for e in entries if e.voucher.isdigit()})
    gaps: list[int] = []
    if len(numbers) > 1 and numbers[-1] - numbers[0] < 1_000_000:
        present = set(numbers)
        gaps = [n for n in range(numbers[0], numbers[-1]) if n not in present]
    tests = [Test(test=k, count=len(v), examples=v[:MAX_EXAMPLES]) for k, v in found.items()]
    tests.append(Test(test="voucher_gaps", count=len(gaps), examples=[]))
    flagged = {e.row for v in found.values() for e in v}
    b = benford(entries)
    notes = [
        f"Round amounts: multiples of {display(p.round_unit)}. Duplicates: same date, "
        "account, amount and text.",
        "Benford: first digits of amounts of 10 or more; mean absolute deviation against "
        "Nigrini's ranges (0.006 close, 0.012 acceptable, 0.015 marginal).",
        "A flagged entry is a pointer for the audit, not an error.",
    ]
    if gaps:
        notes.append(f"Missing voucher numbers: {', '.join(map(str, gaps[:20]))}"
                     + (" ..." if len(gaps) > 20 else "."))  # fmt: skip
    if b and b.entries < 500:
        notes.append("Fewer than 500 amounts: the Benford test is not reliable.")
    return JournalResult(
        entries=len(entries),
        tests=tests,
        benford=b,
        result=len(flagged),
        display=f"{len(flagged)} of {len(entries)} entries flagged",
        assumptions=notes,
        sources=[METHOD] if b else [],
    )


class JournalVerifyInput(BaseModel):
    request: JournalRequest
    computed: JournalResult


def verify_journal_tests(params: JournalVerifyInput) -> Verification:
    """Counts recomputed with other code paths: weekends from ISO weekdays, round amounts by
    integer division, duplicates by counting keys."""
    entries = read_journal(params.request)
    c = {t.test: t.count for t in params.computed.tests}
    unit = Decimal(str(params.request.round_unit))
    keys = Counter((e.date, e.account, e.amount, e.text.lower()) for e in entries)
    checks = [
        check("weekend", sum(1 for e in entries if e.date and e.date.isoweekday() in (6, 7)),
              c["weekend"], EXACT),
        check("round_amounts", sum(1 for e in entries if abs(Decimal(str(e.amount))) >= unit
                                   and Decimal(str(e.amount)) == (Decimal(str(e.amount)) / unit).to_integral_value() * unit),
              c["round_amounts"], EXACT),
        check("duplicates", sum(n for n in keys.values() if n > 1), c["duplicates"], EXACT),
    ]  # fmt: skip
    if params.computed.benford:
        b = benford(entries)
        assert b
        checks.append(check("mad", b.mad, params.computed.benford.mad, Tolerance(absolute=1e-12)))
    return verification(checks, "counts recomputed with other code paths")


# --------------------------------------------------------------------------- sample

CONFIDENCE = {90: Fraction(231, 100), 95: Fraction(3)}


class SampleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)] = Field(
        description="The items (CSV): one row per item with an amount (an open-items list)."
    )
    amount_column: str | None = None
    tolerable_misstatement: Annotated[float, Field(gt=0, le=1e12)] = Field(
        description="Tolerable misstatement in CHF (from the materiality)."
    )
    confidence: Literal[90, 95] = Field(default=95, description="Confidence level, %.")
    seed: Annotated[int, Field(ge=0, le=2**31)] = Field(
        default=1, description="Seed of the random start: the same seed gives the same sample."
    )


class Picked(BaseModel):
    row: int
    amount: float
    values: list[str]


class SampleResult(BaseModel):
    population: float = Field(description="Book value of the items (absolute amounts).")
    items: int
    interval: float = Field(description="Sampling interval in CHF.")
    sample_size: int
    start: float
    sample: list[Picked]
    result: int = Field(description="Items selected.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _items(p: SampleRequest) -> tuple[list[str], list[tuple[int, Decimal, list[str]]]]:
    delimiter = _sniff_delimiter(p.text[:20_000])
    rows = list(csv.reader(io.StringIO(p.text.strip()), delimiter=delimiter))
    if len(rows) < 2:
        raise ToolError("The list has no rows")
    header = [h.strip() for h in rows[0]]
    norm = [_norm(h) for h in header]
    if p.amount_column is not None:
        if p.amount_column not in header:
            raise ToolError(f"Column '{p.amount_column}' not found; columns: {', '.join(header)}")
        idx = header.index(p.amount_column)
    else:
        names = JOURNAL_NAMES["amount"] | {"saldo", "solde", "balance", "offen", "open", "ouvert"}
        hits = [i for i, h in enumerate(norm) if h in names]
        if not hits:
            raise ToolError(f"No amount column found; give amount_column ({', '.join(header)})")
        idx = hits[0]
    body = [(i + 2, (r + [""] * len(header))[: len(header)]) for i, r in enumerate(rows[1:])
            if any(c.strip() for c in r)]  # fmt: skip
    if len(body) > MAX_ENTRIES:
        raise ToolError(f"At most {MAX_ENTRIES} items")
    style = _decimal_style([r[idx] for _, r in body], delimiter)
    items = [(n, v, r) for n, r in body if (v := _amount(r[idx], style)) is not None and v != 0]
    if not items:
        raise ToolError("No item has an amount")
    return header, items


def monetary_unit_sample(params: SampleRequest) -> SampleResult:
    p = params
    _, items = _items(p)
    population = sum((exact(abs(v)) for _, v, _ in items), Fraction(0))
    factor = CONFIDENCE[p.confidence]
    size = math.ceil(population * factor / exact(p.tolerable_misstatement))
    size = max(1, min(size, len(items)))
    interval = population / size
    start = Fraction(random.Random(p.seed).random()) * interval  # noqa: S311 - seeded audit sample
    picked: list[Picked] = []
    cumulative = Fraction(0)
    target = start
    for n, v, r in items:
        upper = cumulative + exact(abs(v))
        if target < upper:
            picked.append(Picked(row=n, amount=float(v), values=r))
            while target < upper:
                target += interval
        cumulative = upper
    notes = [
        f"Monetary unit sampling, no expected error: n = book value x {float(factor):g} "
        f"/ tolerable misstatement ({p.confidence} % confidence, Poisson factor).",
        f"Systematic selection every {display(float(interval))} from a random start "
        f"(seed {p.seed}); an item larger than the interval is always selected.",
        "Negative amounts are taken at their absolute value.",
    ]
    return SampleResult(
        population=float(money(Decimal(population.numerator) / Decimal(population.denominator))),
        items=len(items),
        interval=float(interval),
        sample_size=size,
        start=float(start),
        sample=picked,
        result=len(picked),
        display=f"{len(picked)} item(s) selected out of {len(items)}",
        assumptions=notes,
        sources=[],
    )


class SampleVerifyInput(BaseModel):
    request: SampleRequest
    computed: SampleResult


def verify_monetary_unit_sample(params: SampleVerifyInput) -> Verification:
    """The size recomputed by integer division, and each selected item checked to hold a
    selection point (start + k x interval)."""
    p, c = params.request, params.computed
    _, items = _items(p)
    total = sum(abs(v) for _, v, _ in items)
    factor = CONFIDENCE[p.confidence]
    num = Fraction(str(total)) * factor
    den = Fraction(str(p.tolerable_misstatement))
    size = max(1, min(-(-num.numerator * den.denominator // (num.denominator * den.numerator)),
                      len(items)))  # fmt: skip
    interval = Fraction(str(total)) / size
    start = Fraction(random.Random(p.seed).random()) * interval  # noqa: S311 - seeded audit sample
    bounds, low = {}, Fraction(0)
    for n, v, _ in items:
        bounds[n] = (low, low + Fraction(str(abs(v))))
        low += Fraction(str(abs(v)))
    holds = all(
        math.ceil((bounds[s.row][0] - start) / interval) * interval + start < bounds[s.row][1]
        for s in c.sample
    )
    return verification(
        [check("sample_size", size, c.sample_size, EXACT), check("points", 1, int(holds), EXACT)],
        "size by integer division, each item holds a selection point",
    )


def register(registry: ToolRegistry) -> None:
    registry.tool("audit.analytical", description="Analytical review of a trial balance.")(
        analytical_review
    )
    registry.tool("audit.verify_analytical", description="Recompute.", kind=ValueKind.VALIDATED)(
        verify_analytical_review
    )
    registry.tool("audit.journal", description="Tests of a journal export.")(journal_tests)
    registry.tool("audit.verify_journal", description="Recompute.", kind=ValueKind.VALIDATED)(
        verify_journal_tests
    )
    registry.tool("audit.sample", description="Monetary unit sample of a list of items.")(
        monetary_unit_sample
    )
    registry.tool("audit.verify_sample", description="Recompute.", kind=ValueKind.VALIDATED)(
        verify_monetary_unit_sample
    )
