"""Closing pre-review of a client file: one call runs every check the documents allow.

A fiduciary drops the documents of one client and one year: the trial balance (with the
prior-year column when there is one), optionally the camt.053 statement at the closing
date, the journal export, the turnover declared on each VAT return and the AHV wages
declared to the compensation fund. Python runs the existing checks
(`acc.review`, `vatreturn.vat_reconciliation`, `company.payroll_reconciliation`,
`audit.journal_tests`), puts every finding in one list with an id and an area, looks in
the journal for the entries that carry the same amount as a difference (a lead, not a
proof), and writes the questions to send to the client from fixed templates.

The model only explains: it orders the findings, links them in words and words the note
and the questions. Every amount, lead and question comes from here.

Each finding carries a stable `key` and `refs` (the lines of the documents it comes from,
for the page to show). The reviewer can explain a finding (`explanations`, by key): it then
leaves the findings and the questions, or, for a VAT or wage difference explained by an
amount (exempt turnover, wages outside AHV), the comparison is computed again without it.
"""

from __future__ import annotations

import csv
import datetime as dt
import re
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from heipy.result import Source, ValueKind
from heipy.rules import LenientDate
from heipy.tools import accounts as acc
from heipy.tools import audit, bank, company, vatreturn
from heipy.tools.data import MAX_TEXT, _sniff_delimiter
from heipy.tools.money import display, money
from heipy.tools.registry import ToolRegistry
from heipy.verify import EXACT, HALF_CENTIME, Verification, check, verification

Amount = Annotated[float, Field(ge=0, le=1e12)]
Area = Literal["balance", "bank", "capital", "vat", "payroll", "journal", "changes"]
DATE_WINDOW = 10  # a statement line and a booking this many days apart can match
DATE_GAP = 3  # matched lines further apart are listed
LEAD_DAYS = 45  # journal entries this close to the year end can explain a difference
MAX_LEADS = 3
WAGES = (5000, 5699)  # SME chart: wage accounts, social charges (57xx) excluded
MAX_REFS = 12
Reason = Literal[
    "shareholder_loan", "closing_entry", "next_period", "not_duplicate", "known_change",
    "exempt_turnover", "non_ahv_wages", "other",
]  # fmt: skip
# Reasons that carry an amount, and the check whose comparison they change.
AMOUNT_REASONS: dict[str, str] = {
    "exempt_turnover": "vat_turnover_difference",
    "non_ahv_wages": "wage_difference",
}
Document = Literal["trial_balance", "journal", "bank_statement"]

AREA_OF_CHECK: dict[str, Area] = {
    "unbalanced": "balance",
    "prior_unbalanced": "balance",
    "unclassified": "balance",
    "bank_difference": "bank",
    "capital_loss": "capital",
    "over_indebtedness": "capital",
    "large_change": "changes",
}

# Client questions, one template per check (English; fr/de/it in data/phrases).
QUESTIONS: dict[str, str] = {
    "bank_difference": "The bank account {account} differs from the bank statement at {date} by {amount}. Please send the statement of December and January and tell us about any payment received or made around the year end.",
    "vat_more_booked": "The turnover in the books is {amount} higher than the turnover declared to the ESTV. Was an invoice of the year declared in another period, or is part of the turnover exempt or outside the scope of VAT?",
    "vat_less_booked": "The turnover declared to the ESTV is {amount} higher than the turnover in the books. Is an invoice or a credit note missing in the books?",
    "payroll_more_booked": "The wages in the books are {amount} higher than the AHV wages declared. Was a wage paid outside the payroll (bonus, fees, benefits in kind)?",
    "payroll_less_booked": "The AHV wages declared are {amount} higher than the wages in the books. Please send the annual AHV wage statement and the payroll journal of the year.",
    "cash_negative": "The cash account {account} is negative ({amount}). Please send the cash book and the cash count at the year end.",
    "receivable_credit": "The receivables account {account} shows a credit balance of {amount}. Did a customer pay twice or in advance, or is an invoice missing?",
    "payable_debit": "The supplier account {account} shows a debit balance of {amount}. Is it an advance payment, a credit note to receive or a double payment?",
    "capital_loss": "The accounts show a capital loss ({amount} below half of capital and legal reserves). Are measures planned (subordinated loans, capital increase, waiver of claims)? The board must act (CO art. 725a).",
    "over_indebtedness": "The debts exceed the assets by {amount}. Please tell us at once whether creditors have agreed to subordinate their claims: otherwise the board must notify the court (CO art. 725b).",
    "bank_unbooked": "The bank statement shows {amount} on {date} ({text}) that is not in the books. What is this payment, and which invoice or expense does it relate to?",
    "bank_not_on_statement": "The books show a bank movement of {amount} on {date} ({text}) that is not on the bank statement. Was it really paid, or should it be cancelled?",
    "duplicates": "{count} journal lines look like duplicates (same date, account, amount and text). Was the same invoice booked or paid twice?",
}


JOURNAL_MESSAGES = {
    "duplicates": "Journal: {n} line(s) look like duplicates (same date, account, amount and text)",
    "after_year_end": "Journal: {n} line(s) dated after the year end",
    "no_date": "Journal: {n} line(s) without a date",
    "below_approval_limit": "Journal: {n} line(s) just below the approval limit",
    "voucher_gaps": "Journal: {n} missing voucher number(s)",
}


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=300, description="The finding's key.")
    reason: Reason
    amount: Amount | None = Field(
        default=None, description="Exempt turnover or wages outside AHV, for those reasons."
    )
    comment: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _amount_when_needed(self) -> Explanation:
        if (self.reason in AMOUNT_REASONS) != (self.amount is not None):
            raise ValueError("an amount goes with exempt_turnover and non_ahv_wages only")
        return self


class DossierRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year_end: LenientDate = Field(description="Last day of the financial year.")
    trial_balance: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)] = Field(
        description="The trial balance export (CSV), with the prior-year column if there is one."
    )
    legal_form: acc.LegalForm | None = Field(
        default=None, description="Read from the capital account's label when not given."
    )
    bank_statement: Annotated[str, Field(max_length=bank.MAX_CHARS)] | None = Field(
        default=None, description="camt.053 bank statement (XML) at the closing date."
    )
    bank_account: str | None = Field(
        default=None, description="Account number of the bank in the trial balance."
    )
    journal: Annotated[str, Field(max_length=MAX_TEXT)] | None = Field(
        default=None, description="The journal export of the year (CSV): one row per line."
    )
    declared_turnover: list[Amount] = Field(
        default_factory=list,
        max_length=12,
        description="Figure 200 of each VAT return of the year.",
    )
    ahv_wages: Amount | None = Field(
        default=None, description="AHV wages of the year declared to the compensation fund."
    )
    explanations: list[Explanation] = Field(
        default_factory=list, max_length=200, description="The reviewer's explanations, by key."
    )


class Ref(BaseModel):
    document: Document
    line: int = Field(description="First line in the document as given (1 = first line).")
    end: int = Field(description="Last line, inclusive.")


class Lead(BaseModel):
    row: int = Field(description="Row of the journal export (header = 1).")
    date: dt.date | None
    account: str
    amount: float
    text: str
    voucher: str


class Item(BaseModel):
    id: str
    key: str = Field(description="Stable across runs and years: what an explanation names.")
    area: Area
    check: str
    severity: Literal["critical", "warning", "info"]
    accounts: list[str]
    amount: float = Field(description="CHF; 0 for a journal test, which counts lines instead.")
    count: int | None = Field(
        default=None, description="Journal tests only: number of lines (or voucher numbers)."
    )
    message: str
    source: str
    leads: list[Lead] = Field(
        description="Journal lines with the same amount, near the year end; lines sharing a "
        "voucher are the debit and credit sides of one entry."
    )
    refs: list[Ref] = Field(default_factory=list, description="Where it comes from.")
    explanation: Explanation | None = Field(
        default=None, description="Explained findings only: the reviewer's explanation."
    )


class Question(BaseModel):
    finding: str = Field(description="Id of the finding the question is about.")
    text: str


class BankLine(BaseModel):
    date: str = Field(description="Booking date (YYYY-MM-DD).")
    amount: float = Field(description="Into the account positive, out of it negative.")
    text: str
    voucher: str = Field(default="", description="Journal voucher; empty on the statement.")
    row: int | None = Field(default=None, description="Journal row (header = 1).")


class DateGap(BaseModel):
    statement: BankLine
    ledger: BankLine
    days: int = Field(description="Statement date minus booking date.")


class BankReconciliation(BaseModel):
    account: str
    statement_lines: int
    ledger_lines: int = Field(
        description="Journal lines on the bank account in the statement's period."
    )
    matched: int
    unbooked: list[BankLine] = Field(description="On the statement, not in the books.")
    not_on_statement: list[BankLine] = Field(description="In the books, not on the statement.")
    date_gaps: list[DateGap] = Field(description=f"Matched lines more than {DATE_GAP} days apart.")
    unexplained: float = Field(
        description="Statement less books at the closing date, less unbooked plus not-on-statement lines: 0 when the lines explain the whole difference."
    )


class DossierResult(BaseModel):
    year_end: dt.date
    accounts: int
    figures: acc.Figures
    journal_lines: int = Field(default=0, description="Rows read in the journal.")
    checks_run: list[str]
    checks_skipped: list[str] = Field(
        description="Areas not checked because their document or figures were not given."
    )
    findings: list[Item]
    explained: list[Item] = Field(
        default_factory=list, description="Findings the reviewer explained: no question."
    )
    unused_explanations: list[str] = Field(
        default_factory=list, description="Keys of explanations that matched no finding."
    )
    critical: int
    warnings: int
    notes: int
    bank_reconciliation: BankReconciliation | None = Field(
        default=None, description="Statement lines against the journal's bank lines."
    )
    booked_wages: float | None = Field(
        default=None, description="Wage accounts 5000 to 5699 of the trial balance."
    )
    questions: list[Question]
    result: float = Field(description="Number of critical findings and warnings.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _concerns(account: str, specs: list[str]) -> bool:
    """Whether an account is one of the finding's accounts ("1020") or ranges ("5000-5699")."""
    for spec in specs:
        lo, _, hi = spec.partition("-")
        if account == spec or (hi and account.isdigit() and int(lo) <= int(account) <= int(hi)):
            return True
    return False


def _leads(
    entries: list[audit.Entry], amount: float, year_end: dt.date, accounts: list[str]
) -> list[Lead]:
    """Journal lines of the same amount near the year end, on the finding's accounts or in a
    voucher that books one of them: a line of the same amount elsewhere (a depreciation
    for a wage difference) would be a false lead."""
    target = abs(Decimal(str(amount)))
    if target == 0:
        return []
    vouchers = {e.voucher for e in entries if e.voucher and _concerns(e.account, accounts)}
    hits = [
        e
        for e in entries
        if abs(Decimal(str(e.amount))) == target
        and e.date is not None
        and abs((e.date - year_end).days) <= LEAD_DAYS
        and (_concerns(e.account, accounts) or e.voucher in vouchers)
    ]
    hits.sort(key=lambda e: (abs((e.date - year_end).days) if e.date else 0, e.row))
    return [Lead(**e.model_dump()) for e in hits[:MAX_LEADS]]


def _day(text: str) -> dt.date:
    return dt.date.fromisoformat(text[:10])


def reconcile_bank(
    statement: str, entries: list[audit.Entry], account: str, difference: float
) -> BankReconciliation:
    """Each statement line takes the closest unmatched booking of the same amount on the
    bank account, at most DATE_WINDOW days away. Only bookings within the statement's
    period count: the others belong to another statement."""
    stmt = bank.parse_statement(statement)
    lines = [
        BankLine(
            date=pay.date,
            amount=float(Decimal(str(pay.amount)) * (1 if side == "CRDT" else -1)),
            text=" ".join(x for x in (pay.debtor, pay.info, pay.reference) if x)
            or pay.entry_ref
            or "",
        )
        for side, pay in bank._transactions(stmt)
        if pay.date
    ]
    start = bank._text(stmt, "FrToDt", "FrDtTm") or min((x.date for x in lines), default="")
    end = bank._text(stmt, "FrToDt", "ToDtTm") or max((x.date for x in lines), default="")
    closing = [
        b for b in bank._children(stmt, "Bal") if bank._text(b, "Tp", "CdOrPrtry", "Cd") == "CLBD"
    ]
    if closing:
        end = bank._text(closing[0], "Dt", "Dt") or end
    books = [
        BankLine(
            date=e.date.isoformat(), amount=e.amount, text=e.text, voucher=e.voucher, row=e.row
        )
        for e in entries
        if e.account == account
        and e.date is not None
        and (not start or e.date >= _day(start))
        and (not end or e.date <= _day(end))
    ]
    free = list(books)
    unbooked: list[BankLine] = []
    gaps: list[DateGap] = []
    for line in sorted(lines, key=lambda x: x.date):
        same = [
            b for b in free
            if Decimal(str(b.amount)) == Decimal(str(line.amount))
            and abs((_day(line.date) - _day(b.date)).days) <= DATE_WINDOW
        ]  # fmt: skip
        if not same:
            unbooked.append(line)
            continue
        best = min(same, key=lambda b: abs((_day(line.date) - _day(b.date)).days))
        free.remove(best)
        days = (_day(line.date) - _day(best.date)).days
        if abs(days) > DATE_GAP:
            gaps.append(DateGap(statement=line, ledger=best, days=days))
    open_lines = sum((Decimal(str(x.amount)) for x in unbooked), Decimal(0))
    open_lines -= sum((Decimal(str(x.amount)) for x in free), Decimal(0))
    return BankReconciliation(
        account=account,
        statement_lines=len(lines),
        ledger_lines=len(books),
        matched=len(lines) - len(unbooked),
        unbooked=unbooked,
        not_on_statement=free,
        date_gaps=gaps,
        unexplained=money(Decimal(str(difference)) - open_lines),
    )


def _wages(rows: list[acc.Account]) -> Decimal:
    return sum(
        (Decimal(str(a.balance)) for a in rows if WAGES[0] <= int(a.account[:4]) <= WAGES[1]),
        Decimal(0),
    )


def _offset(text: str) -> int:
    """Lines before the first non-blank one: readers number rows of the stripped text."""
    return text[: len(text) - len(text.lstrip())].count("\n")


def _journal_ref(text: str, row: int) -> Ref:
    line = row + _offset(text)
    return Ref(document="journal", line=line, end=line)


def _tb_lines(text: str, column: str) -> dict[str, int]:
    """Account -> line of the trial balance as given."""
    lines = text.splitlines()
    delimiter = _sniff_delimiter(text[:20_000])
    top = [[h.strip() for h in next(csv.reader([x], delimiter=delimiter), [])]
           for x in lines[: acc.HEADER_SEARCH_ROWS]]  # fmt: skip
    first = next((i for i, cells in enumerate(top) if column in cells), None)  # after any title
    if first is None:
        return {}
    header = top[first]
    col = header.index(column)
    found: dict[str, int] = {}
    for i in range(first + 1, len(lines)):
        cells = next(csv.reader([lines[i]], delimiter=delimiter), [])
        if len(cells) > col and cells[col].strip():
            found.setdefault(cells[col].strip(), i + 1)
    return found


BLOCK = re.compile(r"<(?:\w+:)?(Ntry|Bal)\b[^>]*>.*?</(?:\w+:)?\1>", re.DOTALL)


def _blocks(xml: str) -> list[tuple[str, int, int, str]]:
    """(Ntry or Bal, first line, last line, block text) of a camt.053 statement."""
    return [
        (m.group(1), xml.count("\n", 0, m.start()) + 1, xml.count("\n", 0, m.end()) + 1, m.group(0))
        for m in BLOCK.finditer(xml)
    ]


def _statement_ref(xml: str, line: BankLine) -> Ref | None:
    amount = f"{abs(Decimal(str(line.amount))):.2f}"
    for tag, start, end, block in _blocks(xml):
        amounts = {f"{Decimal(a):.2f}" for a in re.findall(r"Amt[^>]*>\s*([\d.]+)\s*<", block)}
        if tag == "Ntry" and line.date in block and amount in amounts:
            return Ref(document="bank_statement", line=start, end=end)
    return None


def _closing_ref(xml: str) -> Ref | None:
    for tag, start, end, block in _blocks(xml):
        if tag == "Bal" and "CLBD" in block:
            return Ref(document="bank_statement", line=start, end=end)
    return None


def _key(f: acc.Finding, line: BankLine | None) -> str:
    key = f"{f.check}|{','.join(f.accounts)}"
    return f"{key}|{line.date}|{line.amount}" if line else key


def prereview(params: DossierRequest) -> DossierResult:
    p = params
    review = acc.review(
        acc.ReviewRequest(
            text=p.trial_balance,
            legal_form=p.legal_form,
            bank_statement=p.bank_statement,
            bank_account=p.bank_account,
        )
    )
    tb = acc.read(acc.TrialBalanceRequest(text=p.trial_balance))
    entries = audit.read_journal(audit.JournalRequest(text=p.journal)) if p.journal else []
    tb_lines = _tb_lines(p.trial_balance, tb.columns.get("account", ""))
    explained_by = {e.key: e for e in p.explanations if e.reason not in AMOUNT_REASONS}
    amounts = {r: sum((Decimal(str(e.amount or 0)) for e in p.explanations if e.reason == r),
                      Decimal(0)) for r in AMOUNT_REASONS}  # fmt: skip
    refs_of: dict[int, list[Ref]] = {}  # finding -> lines it comes from
    run, skipped = ["balance"], []
    notes: list[str] = []
    sources: list[Source] = [acc.CO, acc.SME_CHART]
    raw: list[tuple[Area, acc.Finding, str | None, int | None]] = []
    for f in review.findings:
        q = f.check if f.check in QUESTIONS else None
        raw.append((AREA_OF_CHECK.get(f.check, "balance"), f, q, None))
        if f.check == "bank_difference" and p.bank_statement:
            closing = _closing_ref(p.bank_statement)
            refs_of[id(f)] = [closing] if closing else []
    reconciliation = None
    lines: dict[int, BankLine] = {}  # bank findings -> their statement or journal line
    if p.bank_statement:
        run.append("bank")
        if entries and review.bank is not None:
            reconciliation = reconcile_bank(
                p.bank_statement, entries, review.bank.account, review.bank.difference
            )
            for line in reconciliation.unbooked:
                raw.append(("bank", finding := acc.Finding(
                    check="bank_unbooked", severity="warning", accounts=[review.bank.account],
                    amount=line.amount, source="camt.053 statement against the journal",
                    message=f"Statement {line.date}: {display(line.amount)} not found in the books ({line.text})"),
                    "bank_unbooked", None))  # fmt: skip
                lines[id(finding)] = line
                ref = _statement_ref(p.bank_statement, line)
                refs_of[id(finding)] = [ref] if ref else []
            for line in reconciliation.not_on_statement:
                raw.append(("bank", finding := acc.Finding(
                    check="bank_not_on_statement", severity="warning", accounts=[review.bank.account],
                    amount=line.amount, source="camt.053 statement against the journal",
                    message=f"Booked {line.date} (voucher {line.voucher}): {display(line.amount)} not on the statement ({line.text})"),
                    "bank_not_on_statement", None))  # fmt: skip
                lines[id(finding)] = line
                if p.journal and line.row:
                    refs_of[id(finding)] = [_journal_ref(p.journal, line.row)]
            if reconciliation.date_gaps:
                raw.append(("bank", gap := acc.Finding(
                    check="bank_date_gaps", severity="info", accounts=[review.bank.account],
                    amount=0, source="camt.053 statement against the journal",
                    message=f"Bank: {len(reconciliation.date_gaps)} line(s) booked more than {DATE_GAP} days away from the statement date"),
                    None, len(reconciliation.date_gaps)))  # fmt: skip
                gap_refs = [
                    _statement_ref(p.bank_statement, g.statement) for g in reconciliation.date_gaps
                ]
                if p.journal:
                    gap_refs += [
                        _journal_ref(p.journal, g.ledger.row)
                        for g in reconciliation.date_gaps
                        if g.ledger.row
                    ]
                refs_of[id(gap)] = [r for r in gap_refs if r]
            if reconciliation.unexplained == 0 and review.bank.difference != 0:
                notes.append("Bank: the lines missing on one side explain the whole difference with the statement.")  # fmt: skip
    else:
        skipped.append("bank")
    if review.capital is not None:
        run.append("capital")

    if p.declared_turnover:
        vat = vatreturn.vat_reconciliation(
            vatreturn.ReconciliationRequest(
                year_end=p.year_end,
                booked_turnover=max(
                    money(Decimal(str(review.figures.net_revenue)) - amounts["exempt_turnover"]),
                    0.0,
                ),
                declared_turnover=p.declared_turnover,
            )
        )
        run.append("vat")
        sources.append(vatreturn.LTVA)
        for c in vat.comparisons:
            if not c.matches:
                key = "vat_more_booked" if c.difference > 0 else "vat_less_booked"
                raw.append(("vat", acc.Finding(
                    check="vat_turnover_difference", severity="warning", accounts=["3000-3899"],
                    amount=c.difference, source="LTVA art. 72",
                    message=f"Turnover in the books {display(c.booked)}, declared {display(c.declared)}: difference {display(c.difference)}"), key, None))  # fmt: skip
        notes.append(f"VAT: turnover booked = revenue accounts 3000 to 3899 ({display(review.figures.net_revenue)}), compared with figure 200 of the returns.")  # fmt: skip
        if amounts["exempt_turnover"]:
            notes.append(f"VAT: {display(float(amounts['exempt_turnover']))} of exempt or out-of-scope turnover, stated by the reviewer, left out of the comparison.")  # fmt: skip
    else:
        skipped.append("vat")

    booked_wages: float | None = None
    if p.ahv_wages is not None:
        booked_wages = money(_wages(tb.accounts))
        pay = company.payroll_reconciliation(
            company.PayrollReconciliationRequest(
                year=max(p.year_end.year, 2025),
                booked_wages=max(money(Decimal(str(booked_wages)) - amounts["non_ahv_wages"]), 0.0),
                ahv_wages=p.ahv_wages,
            )
        )
        run.append("payroll")
        sources.extend(pay.sources)
        if pay.wage_difference != 0:
            key = "payroll_more_booked" if pay.wage_difference > 0 else "payroll_less_booked"
            raw.append(("payroll", acc.Finding(
                check="wage_difference", severity="warning", accounts=["5000-5699"],
                amount=pay.wage_difference, source="AVS/AHV annual wage statement",
                message=f"Wages in the books {display(booked_wages)}, AHV wages declared {display(p.ahv_wages)}: difference {display(pay.wage_difference)}"), key, None))  # fmt: skip
        notes.append("Payroll: wages = accounts 5000 to 5699 of the SME chart; social charges (5700 and up) are left out.")  # fmt: skip
        if amounts["non_ahv_wages"]:
            notes.append(f"Payroll: {display(float(amounts['non_ahv_wages']))} of wages outside AHV, stated by the reviewer, left out of the comparison.")  # fmt: skip
    else:
        skipped.append("payroll")

    if p.journal:
        jt = audit.journal_tests(audit.JournalRequest(text=p.journal, year_end=p.year_end))
        run.append("journal")
        for t in jt.tests:
            if t.count == 0 or t.test in {"round_amounts", "weekend"}:
                continue
            severity: Literal["warning", "info"] = (
                "warning" if t.test in {"duplicates", "after_year_end", "no_date"} else "info"
            )
            raw.append(("journal", jf := acc.Finding(
                check=t.test, severity=severity, accounts=sorted({e.account for e in t.examples}),
                amount=0, source="Journal entry tests",
                message=JOURNAL_MESSAGES.get(t.test, "Journal: {n} line(s) flagged by the test " + t.test).format(n=t.count)),
                t.test if t.test in QUESTIONS else None, t.count))  # fmt: skip
            refs_of[id(jf)] = [_journal_ref(p.journal, e.row) for e in t.examples]
    else:
        skipped.append("journal")

    order = {"critical": 0, "warning": 1, "info": 2}
    raw.sort(key=lambda r: order[r[1].severity])
    findings: list[Item] = []
    explained: list[Item] = []
    used: set[str] = set()
    keys: set[str] = set()
    questions: list[Question] = []
    statement_date = review.bank.statement_date if review.bank else None
    for area, f, qkey, count in raw:
        key = _key(f, lines.get(id(f)))
        n = 2
        while key in keys:
            key = f"{_key(f, lines.get(id(f)))}#{n}"
            n += 1
        keys.add(key)
        leads = (
            _leads(entries, f.amount, p.year_end, f.accounts)
            if area in {"bank", "vat", "payroll"} and entries
            else []
        )
        refs = [Ref(document="trial_balance", line=tb_lines[a], end=tb_lines[a])
                for a in f.accounts if a in tb_lines]  # fmt: skip
        refs += refs_of.get(id(f), [])
        if p.journal:
            refs += [_journal_ref(p.journal, lead.row) for lead in leads]
        item = Item(id="", key=key, area=area, count=count, leads=leads, refs=refs[:MAX_REFS],
                    **f.model_dump())  # fmt: skip
        if key in explained_by:
            used.add(key)
            explained.append(item.model_copy(update={"id": f"E{len(explained) + 1}",
                                                     "explanation": explained_by[key]}))  # fmt: skip
            continue
        fid = f"F{len(findings) + 1}"
        findings.append(item.model_copy(update={"id": fid}))
        bank_explained = reconciliation is not None and reconciliation.unexplained == 0
        if qkey == "bank_difference" and bank_explained:
            qkey = None  # the questions on the missing lines cover it
        if qkey == "bank_unbooked" and any(
            x.account in f.accounts and x.date and x.date > p.year_end for x in leads
        ):
            qkey = None  # booked in the next year: an entry to move, nothing to ask
        if qkey is not None:
            bline = lines.get(id(f))
            text = QUESTIONS[qkey].format(
                account=f.accounts[0] if f.accounts else "",
                amount=display(abs(f.amount)),
                date=bline.date if bline else statement_date or p.year_end.isoformat(),
                text=bline.text if bline else "",
                count=count or 0,
            )
            questions.append(Question(finding=fid, text=text))

    crit = sum(f.severity == "critical" for f in findings)
    warn = sum(f.severity == "warning" for f in findings)
    info = len(findings) - crit - warn
    if explained:
        notes.append(f"Reviewer: {len(explained)} finding(s) explained, left out of the findings and the questions.")  # fmt: skip
    if any(f.leads for f in findings):
        notes.append("A lead is a journal line with exactly the same amount as a difference, dated within 45 days of the year end: a pointer to check, not a proof.")  # fmt: skip
    notes.append("The pre-review prepares the file: it does not replace the review by the fiduciary nor an audit.")  # fmt: skip
    return DossierResult(
        year_end=p.year_end,
        accounts=review.accounts,
        figures=review.figures,
        journal_lines=len({e.row for e in entries}),
        checks_run=run,
        checks_skipped=skipped,
        findings=findings,
        explained=explained,
        unused_explanations=sorted(set(explained_by) - used),
        critical=crit,
        warnings=warn,
        notes=info,
        bank_reconciliation=reconciliation,
        booked_wages=booked_wages,
        questions=questions,
        result=float(crit + warn),
        display=f"{crit} critical finding(s), {warn} warning(s), {len(questions)} question(s) for the client",
        assumptions=[*review.assumptions, *notes],
        sources=sources,
    )


class DossierVerifyInput(BaseModel):
    request: DossierRequest
    computed: DossierResult


def verify_prereview(params: DossierVerifyInput) -> Verification:
    """Counts recomputed from the findings, wages and imbalance from the accounts again."""
    r, c = params.request, params.computed
    rows = acc.read(acc.TrialBalanceRequest(text=r.trial_balance)).accounts
    total = sum((Fraction(str(a.balance)) for a in rows), Fraction(0))
    checks = [
        check("imbalance", total, c.figures.imbalance, HALF_CENTIME),
        check(
            "critical", sum(1 for f in c.findings if f.severity == "critical"), c.critical, EXACT
        ),
        check("warnings", sum(1 for f in c.findings if f.severity == "warning"), c.warnings, EXACT),
    ]
    if c.booked_wages is not None:
        wages = sum(
            (Fraction(str(a.balance)) for a in rows if 50 <= int(a.account[:2]) <= 56),
            Fraction(0),
        )
        checks.append(check("booked_wages", wages, c.booked_wages, HALF_CENTIME))
    for f in c.findings:
        for lead in f.leads:
            checks.append(check(f"lead_{f.id}_{lead.row}", abs(Fraction(str(lead.amount))),
                                abs(Fraction(str(f.amount))), EXACT))  # fmt: skip
    return verification(checks, "counts, wages and leads recomputed from the documents")


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "dossier.prereview",
        description="Closing pre-review of a client file: every check, leads and client questions.",
    )(prereview)
    registry.tool("dossier.verify_prereview", description="Recompute.", kind=ValueKind.VALIDATED)(
        verify_prereview
    )
