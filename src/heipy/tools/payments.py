"""Swiss QR-bill: check the payment data of a QR-bill, build its QR code payload, and create
payment references (QR reference QRR, Creditor Reference SCOR).

Rules follow the Swiss Implementation Guidelines for the QR-bill (SIX, version 2.3, in force
since 2025-11-21: structured addresses only). Check digits come from `python-stdnum`
(IBAN mod 97, ISO 11649, recursive mod 10 of the former ESR); the payload is built by the
`qrbill` library. `qrbill.verify` recomputes every check digit with its own code.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Annotated, Any, Literal

from iso3166 import countries
from pydantic import BaseModel, ConfigDict, Field, RootModel
from stdnum import iban, iso11649
from stdnum.ch import esr
from stdnum.iso7064 import mod_97_10

from heipy.errors import ToolError
from heipy.result import ValueKind
from heipy.tools.registry import ToolRegistry

QR_IID = range(30000, 32000)
IG_VERSION = "Swiss Implementation Guidelines QR-bill 2.3 (SIX), in force since 2025-11-21"


class Address(BaseModel):
    """Structured address (type S), the only type allowed since 2025-11-21."""

    model_config = ConfigDict(extra="forbid")
    name: str
    street: str = ""
    building_number: str = ""
    postal_code: str
    town: str
    country: str = Field(default="CH", description="ISO 3166 alpha-2 code.")


class CheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["check"]
    account: str = Field(description="IBAN or QR-IBAN of the creditor (CH or LI).")
    creditor: Address
    amount: Annotated[float, Field(ge=0)] | None = Field(
        default=None, description="Omit for an open amount."
    )
    currency: str = "CHF"
    debtor: Address | None = None
    reference: str = Field(
        default="", description="QR reference (27 digits), RF reference, or empty."
    )
    message: str = Field(default="", description="Unstructured message (max 140 characters).")


class ReferenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["create_reference"]
    kind: Literal["qrr", "scor"] = Field(
        description="qrr: QR reference for a QR-IBAN; scor: Creditor Reference (ISO 11649)."
    )
    base: str = Field(
        description="Your own number: up to 26 digits for qrr, up to 21 letters or digits for scor."
    )


QrRequest = Annotated[CheckInput | ReferenceInput, Field(discriminator="operation")]


class ProcessInput(RootModel[QrRequest]):
    """One QR-bill operation, selected by `operation`."""


class Check(BaseModel):
    check: str
    ok: bool
    message: str


class QrBillResult(BaseModel):
    operation: str
    valid: bool
    result: str = Field(description="check: 'valid' or 'invalid'; create_reference: the reference.")
    display: str
    checks: list[Check] = Field(default_factory=list)
    account: str | None = None
    account_type: Literal["QR-IBAN", "IBAN"] | None = None
    reference: str | None = None
    reference_type: Literal["QRR", "SCOR", "NON"] | None = None
    reference_formatted: str | None = None
    check_digits: int | None = Field(
        default=None, description="create_reference: the check digit(s) that were added."
    )
    payload: str | None = Field(default=None, description="Text encoded in the Swiss QR Code.")
    assumptions: list[str]


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", value).upper()


def _address_checks(label: str, a: Address) -> list[Check]:
    problems = []
    if not 1 <= len(a.name.strip()) <= 70:
        problems.append("name must have 1 to 70 characters")
    if not a.postal_code.strip() or len(a.postal_code) > 16:
        problems.append("postal code is required (max 16 characters)")
    if not a.town.strip() or len(a.town) > 35:
        problems.append("town is required (max 35 characters)")
    if len(a.street) > 70:
        problems.append("street has more than 70 characters")
    if len(a.building_number) > 16:
        problems.append("building number has more than 16 characters")
    try:
        countries.get(a.country)
        if len(a.country) != 2:
            raise KeyError(a.country)
    except KeyError:
        problems.append(f"'{a.country}' is not an ISO 3166 alpha-2 country code")
    return [
        Check(
            check=f"{label}_address",
            ok=not problems,
            message="; ".join(problems) or "structured address (type S) is complete",
        )
    ]


def _reference_type(ref: str) -> Literal["QRR", "SCOR", "NON"]:
    if not ref:
        return "NON"
    return "SCOR" if ref.startswith("RF") else "QRR"


def check(req: CheckInput) -> QrBillResult:
    account = _compact(req.account)
    ref = _compact(req.reference)
    checks: list[Check] = []

    iban_ok = iban.is_valid(account)
    checks.append(
        Check(
            check="iban_checksum",
            ok=iban_ok,
            message="IBAN check digits are correct" if iban_ok else "IBAN is invalid (mod 97)",
        )
    )
    country_ok = account[:2] in ("CH", "LI")
    checks.append(
        Check(
            check="iban_country",
            ok=country_ok,
            message="CH or LI account" if country_ok else "a QR-bill needs a CH or LI account",
        )
    )
    is_qr_iban = iban_ok and account[4:9].isdigit() and int(account[4:9]) in QR_IID
    ref_type = _reference_type(ref)
    if ref_type == "QRR":
        ref_ok = esr.is_valid(ref) and len(ref) == 27
        message = (
            "QR reference: 27 digits, check digit correct"
            if ref_ok
            else ("QR reference must be 27 digits with a correct check digit (recursive mod 10)")
        )
    elif ref_type == "SCOR":
        ref_ok = iso11649.is_valid(ref)
        message = (
            "Creditor Reference (ISO 11649) is valid"
            if ref_ok
            else ("Creditor Reference is invalid (ISO 11649, mod 97)")
        )
    else:
        ref_ok, message = True, "no reference"
    checks.append(Check(check="reference", ok=ref_ok, message=message))
    if is_qr_iban:
        pair_ok, pair = ref_type == "QRR", "a QR-IBAN requires a QR reference (QRR)"
    else:
        pair_ok, pair = ref_type != "QRR", "a QR reference (QRR) is allowed only with a QR-IBAN"
    checks.append(
        Check(
            check="reference_matches_account", ok=pair_ok, message="consistent" if pair_ok else pair
        )
    )
    if req.amount is not None:
        amount_ok = 0.01 <= req.amount <= 999_999_999.99 and round(req.amount, 2) == req.amount
        checks.append(
            Check(
                check="amount",
                ok=amount_ok,
                message="amount within 0.01 - 999'999'999.99 with at most 2 decimals"
                if amount_ok
                else "amount must be between 0.01 and 999'999'999.99 with at most 2 decimals",
            )
        )
    currency_ok = req.currency in ("CHF", "EUR")
    checks.append(
        Check(
            check="currency",
            ok=currency_ok,
            message="CHF or EUR" if currency_ok else "only CHF and EUR are allowed",
        )
    )
    checks += _address_checks("creditor", req.creditor)
    if req.debtor is not None:
        checks += _address_checks("debtor", req.debtor)
    message_ok = len(req.message) <= 140
    checks.append(
        Check(
            check="message",
            ok=message_ok,
            message="at most 140 characters" if message_ok else "message exceeds 140 characters",
        )
    )

    valid = all(c.ok for c in checks)
    payload = _payload(req, account, ref) if valid else None
    formatted = None
    if ref_type == "QRR" and ref_ok:
        formatted = esr.format(ref)
    elif ref_type == "SCOR" and ref_ok:
        formatted = iso11649.format(ref)
    failed = [c.check for c in checks if not c.ok]
    return QrBillResult(
        operation=req.operation,
        valid=valid,
        result="valid" if valid else "invalid",
        display="valid QR-bill data" if valid else "invalid: " + ", ".join(failed),
        checks=checks,
        account=account,
        account_type="QR-IBAN" if is_qr_iban else "IBAN",
        reference=ref or None,
        reference_type=ref_type,
        reference_formatted=formatted,
        payload=payload,
        assumptions=[
            f"Rules of the {IG_VERSION}.",
            "Checks the data only: whether the account exists or belongs to the creditor "
            "cannot be checked offline.",
        ],
    )


def _payload(req: CheckInput, account: str, ref: str) -> str:
    payload: str = qr_bill(req).qr_data()
    return payload


def qr_bill(req: CheckInput, language: str = "en") -> Any:
    """The `qrbill.QRBill` of valid data (its payload, or its payment part as SVG)."""
    from qrbill import QRBill  # imported here: only needed for valid data

    account, ref = _compact(req.account), _compact(req.reference)

    def addr(a: Address) -> dict[str, str]:
        return {
            "name": a.name,
            "street": a.street,
            "house_num": a.building_number,
            "pcode": a.postal_code,
            "city": a.town,
            "country": a.country,
        }

    try:
        bill = QRBill(
            account=account,
            creditor=addr(req.creditor),
            amount=f"{req.amount:.2f}" if req.amount is not None else None,
            currency=req.currency,
            debtor=addr(req.debtor) if req.debtor else None,
            reference_number=ref or None,
            additional_information=req.message,
            language=language,
        )
    except ValueError as exc:  # should not happen after the checks above
        raise ToolError(f"QR-bill payload could not be built: {exc}") from exc
    return bill


def create_reference(req: ReferenceInput) -> QrBillResult:
    base = _compact(req.base)
    if req.kind == "qrr":
        if not base.isdigit() or not 1 <= len(base) <= 26:
            raise ToolError("A QR reference base must be 1 to 26 digits.")
        digits = base.zfill(26)
        ref = digits + esr.calc_check_digit(digits)
        formatted = esr.format(ref)
        ref_type: Literal["QRR", "SCOR"] = "QRR"
        note = "Left-padded with zeros to 26 digits, then the recursive mod 10 check digit."
    else:
        if not base.isalnum() or not 1 <= len(base) <= 21:
            raise ToolError("A Creditor Reference base must be 1 to 21 letters or digits.")
        ref = "RF" + mod_97_10.calc_check_digits(base + "RF") + base
        formatted = iso11649.format(ref)
        ref_type = "SCOR"
        note = "RF + two ISO 11649 check digits (mod 97) + your reference."
    return QrBillResult(
        operation=req.operation,
        valid=True,
        result=ref,
        display=formatted,
        reference=ref,
        reference_type=ref_type,
        reference_formatted=formatted,
        check_digits=int(ref[-1]) if ref_type == "QRR" else int(ref[2:4]),
        assumptions=[
            note,
            "A QR reference is used only with a QR-IBAN; a Creditor Reference only with an "
            "ordinary IBAN.",
        ],
    )


def process(params: ProcessInput) -> QrBillResult:
    req = params.root
    return check(req) if isinstance(req, CheckInput) else create_reference(req)


# --------------------------------------------------------------------------- reading


class BillingInfo(BaseModel):
    """Swico S1 billing information of a QR-bill (`//S1/10/...`), the tags Heipy reads."""

    invoice_number: str | None = None
    invoice_date: dt.date | None = None
    uid: str | None = Field(default=None, description="CHE-123.456.789, from tag 30.")
    vat_rates: str | None = Field(default=None, description="Tag 32 as written: rate[:net];...")
    conditions: str | None = Field(default=None, description="Tag 40 as written.")


class ReadQrBill(BaseModel):
    """What the Swiss QR Code of a bill says, field by field."""

    account: str
    creditor: Address
    amount: float | None
    currency: str
    debtor: Address | None
    reference_type: str
    reference: str
    message: str
    billing: str = Field(description="Billing information as written (e.g. //S1/10/...).")
    billing_info: BillingInfo | None = None


def _read_address(kind: str, f: list[str]) -> Address | None:
    name, a, b, pcode, town, country = f
    if not name:
        return None
    if kind == "K":  # combined lines (no longer allowed since 2025-11-21, still read)
        pcode, _, town = b.partition(" ")
        return Address(name=name, street=a, postal_code=pcode, town=town, country=country)
    return Address(
        name=name, street=a, building_number=b, postal_code=pcode, town=town, country=country
    )


def _billing_info(text: str) -> BillingInfo | None:
    if not text.startswith("//S1/"):
        return None
    parts = re.split(r"(?<!\\)/", text[5:])
    tags = dict(zip(parts[0::2], (p.replace("\\/", "/") for p in parts[1::2]), strict=False))
    date = None
    if re.fullmatch(r"\d{6}", tags.get("11", "")):
        y, m, d = tags["11"][:2], tags["11"][2:4], tags["11"][4:]
        try:
            date = dt.date(2000 + int(y), int(m), int(d))
        except ValueError:
            date = None
    uid = tags.get("30")
    if uid and re.fullmatch(r"\d{9}", uid):
        uid = f"CHE-{uid[:3]}.{uid[3:6]}.{uid[6:]}"
    return BillingInfo(
        invoice_number=tags.get("10"),
        invoice_date=date,
        uid=uid,
        vat_rates=tags.get("32"),
        conditions=tags.get("40"),
    )


def read_payload(text: str) -> ReadQrBill:
    """Fields of a Swiss QR Code payload (Swiss Implementation Guidelines, version 2.x)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(lines) < 31 or lines[0] != "SPC" or not lines[1].startswith("02"):
        raise ToolError("Not a Swiss QR Code (SPC, version 2)")
    if lines[30] != "EPD":
        raise ToolError("Swiss QR Code without its EPD trailer")
    creditor = _read_address(lines[4], lines[5:11])
    if creditor is None:
        raise ToolError("Swiss QR Code without creditor")
    try:
        amount = float(lines[18]) if lines[18] else None
    except ValueError:
        raise ToolError(f"Swiss QR Code amount {lines[18]!r} is not a number") from None
    billing = lines[31] if len(lines) > 31 else ""
    return ReadQrBill(
        account=lines[3],
        creditor=creditor,
        amount=amount,
        currency=lines[19],
        debtor=_read_address(lines[20], lines[21:27]),
        reference_type=lines[27],
        reference=lines[28],
        message=lines[29],
        billing=billing,
        billing_info=_billing_info(billing),
    )


def as_check_input(bill: ReadQrBill) -> CheckInput:
    return CheckInput(
        operation="check",
        account=bill.account,
        creditor=bill.creditor,
        amount=bill.amount,
        currency=bill.currency,
        debtor=bill.debtor,
        reference=bill.reference,
        message=bill.message,
    )


# --------------------------------------------------------------------------- verification

_MOD10 = (0, 9, 4, 6, 8, 2, 7, 1, 3, 5)


def mod10_check_digit(digits: str) -> str:
    """Recursive modulo 10 (Swiss ESR/QRR), written independently of python-stdnum."""
    carry = 0
    for d in digits:
        carry = _MOD10[(carry + int(d)) % 10]
    return str((10 - carry) % 10)


def mod97_valid(rearranged: str) -> bool:
    """ISO 7064 mod 97-10 on an already rearranged string (letters as A=10 ... Z=35)."""
    number = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(number) % 97 == 1


class VerifyInput(BaseModel):
    request: QrRequest
    computed: QrBillResult


class Verification(BaseModel):
    consistent: bool
    details: dict[str, bool]
    method: str


def verify(params: VerifyInput) -> Verification:
    c = params.computed
    found: dict[str, bool] = {}
    if c.reference:
        ref = c.reference
        if ref.startswith("RF"):
            found["reference"] = ref.isalnum() and mod97_valid(ref[4:] + ref[:4])
        else:
            found["reference"] = (
                len(ref) == 27 and ref.isdigit() and mod10_check_digit(ref[:-1]) == ref[-1]
            )
    if c.account:
        a = c.account
        found["iban_checksum"] = a.isalnum() and len(a) >= 15 and mod97_valid(a[4:] + a[:4])
    reported = {x.check: x.ok for x in c.checks}
    if params.computed.operation == "create_reference":
        consistent = found.get("reference", False) and c.valid
    else:
        consistent = all(reported.get(k) == v for k, v in found.items())
    return Verification(
        consistent=consistent,
        details=found,
        method="independent recursive mod 10 and ISO 7064 mod 97-10 recomputation",
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "qrbill.process",
        description="Check Swiss QR-bill payment data and build its QR payload, or create a "
        "QR reference / Creditor Reference, selected by `operation`.",
    )(process)
    registry.tool(
        "qrbill.verify",
        description="Recompute IBAN and reference check digits of a qrbill.process result "
        "with independent code.",
        kind=ValueKind.VALIDATED,
    )(verify)
