"""Bank statements (ISO 20022 camt.053) matched against QR-bill invoices.

A camt.053 file lists the booked entries of an account. Each entry has one or more
transactions; a QR-bill payment carries the creditor reference of the invoice (QRR, 27
digits, or SCOR, "RF..."), in `RmtInf/Strd/CdtrRefInf/Ref`. Python matches credits to
invoices by that reference only: no fuzzy matching by name or amount, since a wrong match
is worse than an open item the person checks.

Swiss banks deliver camt.053 in several schema versions over the SPS releases; elements
are read by name whatever their namespace. Source: Swiss Payment Standards, "Swiss
Implementation Guidelines Cash Management (camt.052, camt.053, camt.054)", SIX, SPS 2026.

The XML is untrusted: a document type declaration (where entity attacks live) is refused,
and nothing in it is fetched or executed.
"""

from __future__ import annotations

import datetime as dt
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from heipy.errors import ToolError
from heipy.result import Source, ValueKind
from heipy.tools.registry import ToolRegistry
from heipy.verify import EXACT, Verification, check, verification

MAX_CHARS = 5_000_000
MAX_ENTRIES = 20_000
SPS = Source(
    url="https://www.six-group.com/dam/download/banking-services/standardization/sps/"
    "ig-cash-management-sps-2026-de.pdf",
    institution="SIX (Swiss Payment Standards)",
    title="Swiss Implementation Guidelines Cash Management (camt.052, camt.053, camt.054), "
    "SPS 2026",
    retrieved_at=dt.datetime(2026, 12, 8, tzinfo=dt.UTC),
)


def normalise_reference(ref: str) -> str:
    return "".join(ref.split()).upper()


class Invoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: Annotated[str, Field(min_length=1, max_length=40)] = Field(
        description="QR reference (27 digits) or creditor reference (RF...) of the invoice."
    )
    amount: Annotated[float, Field(gt=0, le=1e12)] = Field(description="Invoiced amount.")
    label: Annotated[str, Field(max_length=200)] = Field(
        default="", description="Invoice number or customer, for the report."
    )


class ReconcileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    statement: Annotated[str, Field(min_length=1, max_length=MAX_CHARS)] = Field(
        description="Content of the camt.053 XML file."
    )
    invoices: Annotated[list[Invoice], Field(min_length=1, max_length=10_000)] = Field(
        description="Open invoices: reference and amount."
    )

    @model_validator(mode="after")
    def _unique(self) -> ReconcileRequest:
        seen: set[str] = set()
        for inv in self.invoices:
            ref = normalise_reference(inv.reference)
            if not ref:
                raise ValueError("an invoice reference is empty")
            if ref in seen:
                raise ValueError(f"reference {ref} is given twice")
            seen.add(ref)
        return self


class Payment(BaseModel):
    date: str = Field(description="Booking date (YYYY-MM-DD).")
    amount: float
    currency: str
    reference: str | None
    debtor: str | None
    info: str | None = Field(description="Unstructured remittance text, if any.")
    entry_ref: str | None = Field(description="Bank reference of the entry.")


class InvoiceStatus(BaseModel):
    reference: str
    label: str
    amount: float
    paid: float
    difference: float = Field(description="paid - amount: negative = still owed.")
    status: Literal["paid", "partial", "overpaid", "open"]
    payments: list[Payment]


class ReconcileResult(BaseModel):
    account: str | None = Field(description="IBAN of the statement.")
    period_from: str | None
    period_to: str | None
    currency: str
    entries: int = Field(description="Booked entries read.")
    credits_total: float = Field(description="Sum of credit transactions.")
    debits_total: float = Field(description="Sum of debit transactions (not matched).")
    matched_total: float
    unmatched_total: float = Field(description="Credits with no matching invoice reference.")
    open_total: float = Field(description="Still owed on the invoices (partial and open).")
    opening_balance: float | None
    closing_balance: float | None
    balances_consistent: bool | None = Field(
        description="opening + credits - debits = closing, when both balances are given."
    )
    invoices: list[InvoiceStatus]
    unmatched: list[Payment]
    method: str
    caveats: list[str]
    sources: list[Source]


# --------------------------------------------------------------------------- parsing


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: ET.Element | None, *path: str) -> ET.Element | None:
    for name in path:
        if el is None:
            return None
        el = next((c for c in el if _local(c.tag) == name), None)
    return el


def _children(el: ET.Element, name: str) -> Iterator[ET.Element]:
    return (c for c in el if _local(c.tag) == name)


def _text(el: ET.Element | None, *path: str) -> str | None:
    found = _child(el, *path)
    if found is None or found.text is None:
        return None
    return found.text.strip() or None


def _amount(el: ET.Element | None) -> tuple[Decimal, str] | None:
    if el is None or el.text is None:
        return None
    try:
        value = Decimal(el.text.strip())
    except InvalidOperation as exc:
        raise ToolError(f"Not an amount in the statement: {el.text!r}") from exc
    return value, el.get("Ccy", "")


def parse_statement(text: str) -> ET.Element:
    upper = text.upper()  # a DOCTYPE may follow a long comment: look at the whole text
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ToolError("The XML declares a document type or entities: refused")
    try:
        root = ET.fromstring(text)  # noqa: S314 - DOCTYPE and ENTITY refused above
    except ET.ParseError as exc:
        raise ToolError(f"Not a readable XML file: {exc}") from exc
    stmt = _child(root, "BkToCstmrStmt", "Stmt")
    if _local(root.tag) != "Document" or stmt is None:
        raise ToolError("Not a camt.053 bank statement (Document/BkToCstmrStmt/Stmt missing)")
    parent = _child(root, "BkToCstmrStmt")
    stmt_parent = root if parent is None else parent
    if sum(1 for _ in _children(stmt_parent, "Stmt")) != 1:
        raise ToolError("The file holds several statements: upload one account at a time")
    return stmt


def _booked(entry: ET.Element) -> bool:
    status = _text(entry, "Sts") or _text(entry, "Sts", "Cd")
    return status in (None, "BOOK")


def _balance(stmt: ET.Element, code: str) -> Decimal | None:
    for bal in _children(stmt, "Bal"):
        if _text(bal, "Tp", "CdOrPrtry", "Cd") == code:
            amt = _amount(_child(bal, "Amt"))
            if amt is None:
                return None
            sign = -1 if _text(bal, "CdtDbtInd") == "DBIT" else 1
            return sign * amt[0]
    return None


def _debtor(tx: ET.Element) -> str | None:
    return _text(tx, "RltdPties", "Dbtr", "Nm") or _text(tx, "RltdPties", "Dbtr", "Pty", "Nm")


def _transactions(stmt: ET.Element) -> Iterator[tuple[str, Payment]]:
    """(CRDT or DBIT, payment) for every transaction of every booked entry."""
    for count, entry in enumerate(_children(stmt, "Ntry"), 1):
        if count > MAX_ENTRIES:
            raise ToolError(f"More than {MAX_ENTRIES} entries in the statement")
        if not _booked(entry):
            continue
        amount = _amount(_child(entry, "Amt"))
        if amount is None:
            raise ToolError("An entry has no amount")
        side = _text(entry, "CdtDbtInd") or ""
        date = _text(entry, "BookgDt", "Dt") or (_text(entry, "BookgDt", "DtTm") or "")[:10]
        details = [tx for d in _children(entry, "NtryDtls") for tx in _children(d, "TxDtls")]
        for tx in details or [entry]:
            tx_amount = _amount(_child(tx, "Amt")) or _amount(_child(tx, "AmtDtls", "TxAmt", "Amt"))
            if tx_amount is None or tx is entry:
                if len(details) > 1:
                    raise ToolError("A batch entry has a transaction without amount")
                tx_amount = amount
            yield (
                side,
                Payment(
                    date=date,
                    amount=float(tx_amount[0]),
                    currency=tx_amount[1] or amount[1],
                    reference=_text(tx, "RmtInf", "Strd", "CdtrRefInf", "Ref"),
                    debtor=_debtor(tx),
                    info=_text(tx, "RmtInf", "Ustrd"),
                    entry_ref=_text(entry, "AcctSvcrRef"),
                ),
            )


# --------------------------------------------------------------------------- reconcile


def _sum(values: list[float]) -> Decimal:
    return sum((Decimal(str(v)) for v in values), Decimal(0))


def reconcile(params: ReconcileRequest) -> ReconcileResult:
    """Match the credits of a camt.053 statement to invoices by their reference."""
    stmt = parse_statement(params.statement)
    by_ref = {normalise_reference(i.reference): i for i in params.invoices}
    paid: dict[str, list[Payment]] = {ref: [] for ref in by_ref}
    unmatched: list[Payment] = []
    credits: list[float] = []
    debits: list[float] = []
    currencies: set[str] = set()
    for side, pay in _transactions(stmt):
        currencies.add(pay.currency)
        if side == "DBIT":
            debits.append(pay.amount)
            continue
        if side != "CRDT":
            raise ToolError(f"Unknown credit/debit indicator {side!r}")
        credits.append(pay.amount)
        ref = normalise_reference(pay.reference or "")
        paid.get(ref, unmatched).append(pay)
    entries = sum(1 for e in _children(stmt, "Ntry") if _booked(e))
    if len(currencies) > 1:
        raise ToolError(f"Several currencies in one statement: {sorted(currencies)}")
    statuses = []
    for ref, inv in by_ref.items():
        got = _sum([p.amount for p in paid[ref]])
        diff = got - Decimal(str(inv.amount))
        status: Literal["paid", "partial", "overpaid", "open"] = (
            "open"
            if not paid[ref]
            else "paid"
            if diff == 0
            else "partial"
            if diff < 0
            else "overpaid"
        )
        statuses.append(
            InvoiceStatus(
                reference=ref,
                label=inv.label,
                amount=inv.amount,
                paid=float(got),
                difference=float(diff),
                status=status,
                payments=paid[ref],
            )
        )
    opening, closing = _balance(stmt, "OPBD"), _balance(stmt, "CLBD")
    consistent = (
        opening + _sum(credits) - _sum(debits) == closing
        if opening is not None and closing is not None
        else None
    )
    caveats = []
    if consistent is False:
        caveats.append(
            "Opening balance + credits - debits does not give the closing balance: the file "
            "may be incomplete, or hold entries that are not booked yet."
        )
    if unmatched:
        caveats.append(
            f"{len(unmatched)} credit(s) carry no reference of the invoices given: check them "
            "by hand (payments without a QR reference, or invoices missing from the list)."
        )
    return ReconcileResult(
        account=_text(stmt, "Acct", "Id", "IBAN"),
        period_from=(_text(stmt, "FrToDt", "FrDtTm") or "")[:10] or None,
        period_to=(_text(stmt, "FrToDt", "ToDtTm") or "")[:10] or None,
        currency=next(iter(currencies), ""),
        entries=entries,
        credits_total=float(_sum(credits)),
        debits_total=float(_sum(debits)),
        matched_total=float(_sum([p.amount for ps in paid.values() for p in ps])),
        unmatched_total=float(_sum([p.amount for p in unmatched])),
        open_total=float(_sum([-s.difference for s in statuses if s.difference < 0])),
        opening_balance=float(opening) if opening is not None else None,
        closing_balance=float(closing) if closing is not None else None,
        balances_consistent=consistent,
        invoices=statuses,
        unmatched=unmatched,
        method="credits matched to invoices by the creditor reference only (spaces ignored); "
        "debits are counted but not matched; entries not booked are left out",
        caveats=caveats,
        sources=[SPS],
    )


class ReconcileVerifyInput(BaseModel):
    request: ReconcileRequest
    computed: ReconcileResult


def verify(params: ReconcileVerifyInput) -> Verification:
    """Entry-level totals of the file against the transaction-level totals of the result."""
    stmt = parse_statement(params.request.statement)
    entry_credit = Decimal(0)
    entry_debit = Decimal(0)
    for entry in _children(stmt, "Ntry"):
        if not _booked(entry):
            continue
        amt = _amount(_child(entry, "Amt"))
        assert amt is not None  # reconcile refused entries without amount
        if _text(entry, "CdtDbtInd") == "CRDT":
            entry_credit += amt[0]
        else:
            entry_debit += amt[0]
    c = params.computed
    per_invoice = _sum([p.amount for s in c.invoices for p in s.payments])
    return verification(
        [
            check("credits_total", entry_credit, c.credits_total, EXACT),
            check("debits_total", entry_debit, c.debits_total, EXACT),
            check(
                "matched_plus_unmatched",
                entry_credit,
                _sum([c.matched_total, c.unmatched_total]),
                EXACT,
            ),
            check("matched_total", per_invoice, c.matched_total, EXACT),
        ],
        "entry amounts of the file summed again, against the transactions of the result",
        conditions={
            "every invoice reported once": len(c.invoices) == len(params.request.invoices),
        },
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "bank.reconcile",
        description="Match the credits of a camt.053 statement to QR-bill invoices.",
    )(reconcile)
    registry.tool(
        "bank.verify_reconcile",
        description="Recompute statement totals from the entry amounts.",
        kind=ValueKind.VALIDATED,
    )(verify)
