"""Checks of an invoice or a payslip read from a PDF.

The amounts are read from the document (by the model, with the page where each was found,
then confirmed by the person); this module only recomputes. An invoice: the VAT rates in
force on its date (LTVA art. 25), VAT = taxable amount x rate, the lines add up to the
subtotal, subtotal + VAT = total, the supplier's UID and the IBAN check digits. A payslip:
AHV/IV/EO and ALV employee contributions at the rates of its year (`tools.payroll`), and
gross - deductions + allowances = net.

A difference up to 5 centimes is accepted: Swiss amounts are often rounded to 0.05.
Nothing is corrected silently: each check says what was expected and what was found.
"""

from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from stdnum import iban as iban_check
from stdnum.ch import uid as uid_check

from heipy.errors import ToolError
from heipy.result import Source
from heipy.rules import Rule
from heipy.tools import payments, payroll, vat
from heipy.tools.money import dec, display, percent
from heipy.tools.registry import ToolRegistry
from heipy.units import RATIO

TOLERANCE = Decimal("0.05")
Amount = Annotated[float, Field(ge=-1e9, le=1e9)]
Status = Literal["ok", "mismatch", "invalid", "missing", "info"]


class Check(BaseModel):
    name: str
    status: Status
    expected: float | None = None
    found: float | None = None
    difference: float | None = None
    message: str


class _Report(BaseModel):
    checks: list[Check]
    all_ok: bool = Field(description="True when no check is a mismatch, invalid or missing.")
    issues: int = Field(description="Checks that are a mismatch, invalid or missing.")
    sources: list[Source]
    notes: list[str] = Field(default_factory=list)


def _round(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _compare(name: str, expected: Decimal, found: float, what: str) -> Check:
    diff = dec(found) - _round(expected)
    ok = abs(diff) <= TOLERANCE
    message = (
        f"{what}: {display(found)} as expected"
        if ok
        else f"{what}: {display(found)} on the document, {display(_round(expected))} expected "
        f"(difference {display(diff)})"
    )
    return Check(
        name=name,
        status="ok" if ok else "mismatch",
        expected=float(_round(expected)),
        found=found,
        difference=float(diff),
        message=message,
    )


def _report(checks: list[Check], rule: Rule[Any]) -> dict[str, Any]:
    issues = sum(c.status in ("mismatch", "invalid", "missing") for c in checks)
    return {
        "checks": checks,
        "all_ok": issues == 0,
        "issues": issues,
        "sources": list(rule.sources),
        "notes": list(rule.notes),
    }


# --------------------------------------------------------------------------- invoice


class VatLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rate: float = Field(ge=0, le=0.5, json_schema_extra=RATIO, description="0.081 for 8.1 %.")
    net: Amount | None = Field(default=None, description="Taxable amount, excluding VAT.")
    vat: Amount | None = Field(default=None, description="VAT charged at this rate.")


class InvoiceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: dt.date = Field(description="Invoice date (or date of the supply).")
    total: Amount = Field(description="Amount due, VAT included.")
    subtotal: Amount | None = Field(default=None, description="Total excluding VAT.")
    vat_total: Amount | None = Field(default=None, description="All VAT charged.")
    vat_lines: list[VatLine] = Field(
        default_factory=list, max_length=4, description="One line per VAT rate."
    )
    items: list[Amount] = Field(
        default_factory=list, max_length=500, description="Amounts of the invoice lines."
    )
    items_include_vat: bool = Field(
        default=False, description="True when the line amounts include VAT."
    )
    uid: Annotated[str, Field(max_length=40)] | None = Field(
        default=None, description="Supplier's UID / VAT number, e.g. CHE-123.456.789 MWST."
    )
    iban: Annotated[str, Field(max_length=42)] | None = None
    qr_payload: Annotated[str, Field(max_length=1000)] | None = Field(
        default=None,
        description="Text of the Swiss QR Code of the payment part, read from the PDF by Python.",
    )


class InvoiceResult(_Report):
    date: dt.date
    rates_in_force: dict[str, float] = Field(json_schema_extra=RATIO)
    expected_vat: float | None = Field(description="VAT recomputed from the taxable amounts.")
    expected_total: float | None = Field(description="Subtotal plus VAT, recomputed.")
    qr_iban: bool | None = Field(default=None, description="The IBAN is a QR-IBAN.")
    qr_bill: payments.ReadQrBill | None = Field(
        default=None, description="What the Swiss QR Code says: payee, account, amount, reference."
    )


def check_invoice(p: InvoiceInput) -> InvoiceResult:
    """Recompute an invoice: VAT rates and amounts, sums, UID and IBAN."""
    if p.date < vat.RATES.first_day:
        raise ToolError(f"VAT rates are pinned from {vat.RATES.first_day} only")
    rule = vat.RATES.at(p.date)
    rates = {
        "normal": rule.value.normal,
        "reduced": rule.value.reduced,
        "accommodation": rule.value.accommodation,
    }
    checks: list[Check] = []
    lines = list(p.vat_lines)
    # One rate, no taxable amount on its line: the subtotal is that amount.
    if len(lines) == 1 and lines[0].net is None and p.subtotal is not None:
        lines = [lines[0].model_copy(update={"net": p.subtotal})]

    legal = set(rates.values())
    listed = ", ".join(percent(r) for r in rates.values())
    expected_vat = Decimal(0)
    vat_known = bool(lines) and all(line.net is not None for line in lines)
    for n, line in enumerate(lines, 1):
        rate = dec(line.rate)
        if rate != 0 and rate not in legal:
            checks.append(
                Check(
                    name=f"rate_{n}",
                    status="invalid",
                    found=line.rate,
                    message=f"{percent(rate)} is not a Swiss VAT rate on {p.date} ({listed})",
                )
            )
        if line.net is not None:
            expected = dec(line.net) * rate
            expected_vat += _round(expected)
            if line.vat is not None:
                checks.append(
                    _compare(
                        f"vat_{n}",
                        expected,
                        line.vat,
                        f"VAT at {percent(rate)} on {display(line.net)}",
                    )
                )
    nets = [dec(line.net) for line in lines if line.net is not None]
    if p.subtotal is not None and len(nets) == len(lines) and len(lines) > 1:
        checks.append(_compare("subtotal", sum(nets, Decimal(0)), p.subtotal, "Subtotal"))
    charged = [dec(line.vat) for line in lines if line.vat is not None]
    if p.vat_total is not None and len(lines) > 1 and len(charged) == len(lines):
        checks.append(_compare("vat_total", sum(charged, Decimal(0)), p.vat_total, "Total VAT"))
    if p.vat_total is not None and vat_known and not charged:
        checks.append(_compare("vat_total", expected_vat, p.vat_total, "Total VAT"))

    vat_amount: Decimal | None = (
        dec(p.vat_total)
        if p.vat_total is not None
        else sum(charged, Decimal(0))
        if charged and len(charged) == len(lines)
        else expected_vat
        if vat_known
        else None
    )
    subtotal: Decimal | None = (
        dec(p.subtotal) if p.subtotal is not None else sum(nets, Decimal(0)) if vat_known else None
    )
    expected_total = None
    if subtotal is not None and vat_amount is not None:
        expected_total = subtotal + vat_amount
        checks.append(_compare("total", expected_total, p.total, "Total including VAT"))
    elif subtotal is None and vat_amount is None and not p.items:
        checks.append(
            Check(
                name="total",
                status="missing",
                found=p.total,
                message="No subtotal or VAT amount to check the total against",
            )
        )
    if p.items:
        items = sum((dec(x) for x in p.items), Decimal(0))
        if p.items_include_vat:
            checks.append(_compare("items", items, p.total, "Invoice lines (VAT included)"))
        elif subtotal is not None:
            checks.append(_compare("items", items, float(subtotal), "Invoice lines"))
        else:
            checks.append(_compare("items", items, p.total, "Invoice lines"))

    charges_vat = any(dec(line.rate) > 0 for line in lines) or bool(p.vat_total)
    checks.append(_uid(p.uid, charges_vat))
    qr = None
    if p.iban is not None:
        iban_result, qr = _iban(p.iban)
        checks.append(iban_result)
    bill = None
    if p.qr_payload is not None:
        bill = payments.read_payload(p.qr_payload)
        checks += _qr_checks(bill, p)
    return InvoiceResult(
        **_report(checks, rule),
        date=p.date,
        rates_in_force={k: float(v) for k, v in rates.items()},
        expected_vat=float(_round(expected_vat)) if vat_known else None,
        expected_total=float(_round(expected_total)) if expected_total is not None else None,
        qr_iban=qr,
        qr_bill=bill,
    )


def _qr_checks(bill: payments.ReadQrBill, p: InvoiceInput) -> list[Check]:
    """The payment part against the QR-bill rules and against the invoice itself."""
    result = payments.check(payments.as_check_input(bill))
    failed = [c.message for c in result.checks if not c.ok]
    out = [
        Check(
            name="qr_bill",
            status="ok" if result.valid else "invalid",
            message="The Swiss QR Code follows the QR-bill rules (IBAN, reference, addresses)"
            if result.valid
            else "The Swiss QR Code breaks QR-bill rules: " + "; ".join(failed),
        )
    ]
    if bill.amount is None:
        out.append(
            Check(name="qr_amount", status="info", message="The QR-bill leaves the amount open")
        )
    else:
        out.append(_compare("qr_amount", dec(p.total), bill.amount, "Amount in the QR code"))
    if p.iban is not None and iban_check.is_valid(iban_check.compact(p.iban)):
        same = iban_check.compact(p.iban) == iban_check.compact(bill.account)
        out.append(
            Check(
                name="qr_account",
                status="ok" if same else "mismatch",
                message="The QR code pays the account shown on the invoice"
                if same
                else f"The QR code pays {iban_check.format(bill.account)}, the invoice shows "
                f"{iban_check.format(iban_check.compact(p.iban))}",
            )
        )
    return out


def _uid(text: str | None, charges_vat: bool) -> Check:
    if text is None:
        return Check(
            name="uid",
            status="missing" if charges_vat else "info",
            message="No UID / VAT number: an invoice that charges VAT must show the "
            "supplier's VAT number (LTVA art. 26 al. 2)"
            if charges_vat
            else "No UID given",
        )
    words = text.upper().replace("CHE ", "CHE-").split()
    number = words[0] if words else ""
    suffix = " ".join(words[1:])
    if not uid_check.is_valid(number):
        return Check(name="uid", status="invalid", message=f"'{text}' is not a valid UID")
    if charges_vat and suffix not in ("MWST", "TVA", "IVA", "VAT"):
        return Check(
            name="uid",
            status="info",
            message=f"UID {uid_check.format(number)} is valid; add MWST/TVA/IVA to show it is "
            "the VAT number",
        )
    return Check(name="uid", status="ok", message=f"UID {uid_check.format(number)} is valid")


def _iban(text: str) -> tuple[Check, bool | None]:
    compact = iban_check.compact(text)
    if not iban_check.is_valid(compact):
        return Check(name="iban", status="invalid", message=f"'{text}' is not a valid IBAN"), None
    qr = compact[:2] in ("CH", "LI") and 30000 <= int(compact[4:9]) <= 31999
    kind = "QR-IBAN (needs a QR reference)" if qr else "IBAN"
    return Check(
        name="iban", status="ok", message=f"{kind} {iban_check.format(compact)} is valid"
    ), qr


# --------------------------------------------------------------------------- payslip


class Deduction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: Annotated[str, Field(max_length=80)]
    amount: Amount


class PayslipInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: Annotated[int, Field(ge=2000, le=2100)] = Field(description="Year of the payslip.")
    gross: Amount = Field(description="Gross salary of the month subject to AHV.")
    ahv_iv_eo: Amount | None = Field(
        default=None, description="Employee AHV/IV/EO (AVS/AI/APG) deduction."
    )
    alv: Amount | None = Field(default=None, description="Employee ALV (AC) deduction.")
    other_deductions: list[Deduction] = Field(
        default_factory=list,
        max_length=20,
        description="Other deductions: BVG/LPP, NBU/AANP, KTG, withholding tax...",
    )
    allowances: Amount = Field(
        default=0, description="Family allowances and other amounts added, not subject to AHV."
    )
    expenses: Amount = Field(default=0, description="Expense reimbursements added.")
    net: Amount | None = Field(
        default=None,
        description="Net salary paid. Leave empty when the person asks what the net should be.",
    )

    @model_validator(mode="after")
    def _deductions_positive(self) -> PayslipInput:
        # Payslips print deductions with a minus sign ("AHV/IV/EO -339.20"): a deduction
        # is subtracted whatever its sign.
        if self.ahv_iv_eo is not None:
            self.ahv_iv_eo = abs(self.ahv_iv_eo)
        if self.alv is not None:
            self.alv = abs(self.alv)
        for d in self.other_deductions:
            d.amount = abs(d.amount)
        if self.ahv_iv_eo is None and self.alv is None and not self.other_deductions:
            # Without a single deduction there is nothing to check, and the net would be
            # the gross: ask for the payslip's lines instead.
            raise ValueError("give the deductions of the payslip (AHV/IV/EO, ALV, BVG...)")
        return self


class PayslipResult(_Report):
    year: int
    ahv_iv_eo_rate: float = Field(json_schema_extra=RATIO)
    alv_rate: float = Field(json_schema_extra=RATIO)
    alv_monthly_ceiling: float
    expected_ahv_iv_eo: float
    expected_alv: float
    expected_net: float
    deductions_total: float


def check_payslip(p: PayslipInput) -> PayslipResult:
    """Recompute a monthly payslip: AHV/IV/EO, ALV, and gross - deductions = net."""
    rule = payroll.PARAMETERS.for_year(p.year)
    y = rule.value
    gross = dec(p.gross)
    ahv_rate = y.ahv + y.iv + y.eo
    ceiling = y.alv_cap / 12
    ahv = gross * ahv_rate
    alv = min(gross, ceiling) * y.alv
    checks: list[Check] = []
    if p.ahv_iv_eo is not None:
        what = f"AHV/IV/EO {percent(ahv_rate)} of {display(p.gross)}"
        checks.append(_compare("ahv_iv_eo", ahv, p.ahv_iv_eo, what))
    else:
        checks.append(
            Check(name="ahv_iv_eo", status="missing", message="No AHV/IV/EO deduction found")
        )
    if p.alv is not None:
        what = f"ALV {percent(y.alv)} of {display(min(gross, ceiling))}"
        checks.append(_compare("alv", alv, p.alv, what))
        if gross > ceiling:
            checks.append(
                Check(
                    name="alv_ceiling",
                    status="info",
                    message=f"ALV is due only up to {display(y.alv_cap)} a year: the check uses "
                    f"one twelfth ({display(ceiling)}); bonuses or a 13th salary change that",
                )
            )
    else:
        checks.append(Check(name="alv", status="missing", message="No ALV deduction found"))
    found = [dec(x) for x in (p.ahv_iv_eo, p.alv) if x is not None]
    deductions = sum(found + [dec(d.amount) for d in p.other_deductions], Decimal(0))
    expected_net = gross - deductions + dec(p.allowances) + dec(p.expenses)
    if p.net is not None:
        checks.append(
            _compare("net", expected_net, p.net, "Net salary (gross - deductions + additions)")
        )
    else:
        checks.append(
            Check(
                name="net",
                status="info",
                message=f"Net salary expected: {display(_round(expected_net))} "
                "(gross - deductions + additions)",
            )
        )
    if p.other_deductions:
        listed = ", ".join(f"{d.label} {display(d.amount)}" for d in p.other_deductions)
        checks.append(
            Check(
                name="plan_specific",
                status="info",
                message=f"Not checked (rates depend on the employer's plans): {listed}",
            )
        )
    return PayslipResult(
        **_report(checks, rule),
        year=p.year,
        ahv_iv_eo_rate=float(ahv_rate),
        alv_rate=float(y.alv),
        alv_monthly_ceiling=float(ceiling),
        expected_ahv_iv_eo=float(_round(ahv)),
        expected_alv=float(_round(alv)),
        expected_net=float(_round(expected_net)),
        deductions_total=float(deductions),
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "checks.invoice",
        description="Check an invoice: VAT rates in force, VAT amounts, sums, UID and IBAN.",
    )(check_invoice)
    registry.tool(
        "checks.payslip",
        description="Check a monthly payslip: AHV/IV/EO, ALV and the net salary.",
    )(check_payslip)
