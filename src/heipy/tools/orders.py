"""Payment orders for the e-banking: an ISO 20022 pain.001 file (credit transfers).

Reduced scope, said in every result: domestic transfers in CHF or EUR to Swiss or
Liechtenstein IBANs and QR-IBANs, with a QR reference, a Creditor Reference (RF) or a
free message. One payment group per currency, debtor agent identified by the institution
id (IID) read from the debtor's IBAN. The XML follows the ISO pain.001.001.09 schema and
is validated against it in the tests; the Swiss Payment Standards (SIX, SPS) restrict it
further, so the bank's own validation decides. The person uploads and signs the file in
their e-banking: nothing is sent from here.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import xml.etree.ElementTree as ET
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from stdnum import iban as iban_check
from stdnum import iso11649

from heipy.errors import ToolError
from heipy.result import Source, ValueKind
from heipy.tools.payments import QR_IID, mod10_check_digit
from heipy.tools.registry import ToolRegistry
from heipy.verify import EXACT, Verification, check, verification

NS = "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"
SPS = Source(
    url="https://www.six-group.com/dam/download/banking-services/standardization/sps/"
    "ig-credit-transfer-sps-2026-fr.pdf",
    institution="SIX (Swiss Payment Standards)",
    title="Swiss Implementation Guidelines Credit Transfer (pain.001), SPS 2026 version 2.3",
    retrieved_at=dt.datetime(2026, 12, 8, tzinfo=dt.UTC),
)
Text70 = Annotated[str, Field(min_length=1, max_length=70)]


def _swiss_iban(value: str) -> str:
    compact = iban_check.compact(value)
    if not iban_check.is_valid(compact):
        raise ValueError(f"{value} is not a valid IBAN")
    if compact[:2] not in ("CH", "LI"):
        raise ValueError("only Swiss and Liechtenstein IBANs are supported (domestic transfers)")
    return compact


def _iid(iban: str) -> int:
    return int(iban[4:9])


class Transfer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    creditor: Text70 = Field(description="Name of the payee.")
    town: Annotated[str, Field(min_length=1, max_length=35)] = Field(description="Payee's town.")
    country: Annotated[str, Field(pattern=r"^[A-Z]{2}$")] = Field(
        default="CH", description="Payee's country, ISO code."
    )
    iban: str = Field(description="IBAN or QR-IBAN of the payee (CH or LI).")
    amount: Annotated[float, Field(gt=0, le=1e9)]
    currency: Literal["CHF", "EUR"] = "CHF"
    reference: Annotated[str, Field(max_length=40)] = Field(
        default="", description="QR reference (27 digits) or Creditor Reference (RF...)."
    )
    message: Annotated[str, Field(max_length=140)] = Field(
        default="", description="Free message, when there is no reference."
    )

    @field_validator("iban")
    @classmethod
    def _iban(cls, v: str) -> str:
        return _swiss_iban(v)

    @field_validator("reference")
    @classmethod
    def _ref(cls, v: str) -> str:
        ref = "".join(v.split()).upper()
        if not ref:
            return ""
        if ref.startswith("RF"):
            if not iso11649.is_valid(ref):
                raise ValueError(f"{v} is not a valid Creditor Reference (RF)")
        elif not (len(ref) == 27 and ref.isdigit() and mod10_check_digit(ref[:26]) == ref[26]):
            raise ValueError(f"{v} is not a valid QR reference (27 digits, mod 10)")
        return ref

    @model_validator(mode="after")
    def _pair(self) -> Transfer:
        qr_iban = _iid(self.iban) in QR_IID
        qrr = bool(self.reference) and not self.reference.startswith("RF")
        if qr_iban and not qrr:
            raise ValueError(f"{self.creditor}: a QR-IBAN needs a QR reference")
        if qrr and not qr_iban:
            raise ValueError(f"{self.creditor}: a QR reference needs a QR-IBAN")
        if self.reference and self.message:
            raise ValueError(f"{self.creditor}: give a reference or a message, not both")
        if Decimal(str(self.amount)) != Decimal(str(self.amount)).quantize(Decimal("0.01")):
            raise ValueError(f"{self.creditor}: amount has more than two decimals")
        return self


class PaymentOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    debtor: Text70 = Field(description="Name of the account holder who pays.")
    debtor_iban: str = Field(description="IBAN of the account to debit (CH or LI).")
    execution_date: dt.date = Field(description="Requested execution date.")
    transfers: Annotated[list[Transfer], Field(min_length=1, max_length=1000)]
    created_at: dt.datetime | None = Field(
        default=None, description="Creation time written in the file (default: now, UTC)."
    )

    @field_validator("debtor_iban")
    @classmethod
    def _iban(cls, v: str) -> str:
        compact = _swiss_iban(v)
        if _iid(compact) in QR_IID:
            raise ValueError("the debtor account cannot be a QR-IBAN")
        return compact


class PaymentGroup(BaseModel):
    currency: str
    transfers: int
    total: float


class PaymentOrderResult(BaseModel):
    xml: str = Field(description="The pain.001 file, to upload in the e-banking.")
    file_name: str
    message_id: str
    transfers: int
    control_sum: float = Field(description="Sum of all amounts, every currency together.")
    groups: list[PaymentGroup]
    execution_date: str
    method: str
    caveats: list[str]
    sources: list[Source]


def _sub(parent: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    el = ET.SubElement(parent, f"{{{NS}}}{tag}", attrs)
    if text is not None:
        el.text = text
    return el


def _money(x: Decimal) -> str:
    return f"{x:.2f}"


def payment_order(params: PaymentOrderRequest) -> PaymentOrderResult:
    """Build a pain.001 file with one payment group per currency."""
    created = (params.created_at or dt.datetime.now(dt.UTC)).replace(microsecond=0)
    if created.tzinfo is None:
        created = created.replace(tzinfo=dt.UTC)
    digest = hashlib.sha256(params.model_dump_json(exclude={"created_at"}).encode()).hexdigest()
    msg_id = f"HEIPY-{created:%Y%m%d%H%M%S}-{digest[:12]}"
    amounts = [Decimal(str(t.amount)) for t in params.transfers]
    ET.register_namespace("", NS)
    doc = ET.Element(f"{{{NS}}}Document")
    root = _sub(doc, "CstmrCdtTrfInitn")
    hdr = _sub(root, "GrpHdr")
    _sub(hdr, "MsgId", msg_id)
    _sub(hdr, "CreDtTm", created.isoformat())
    _sub(hdr, "NbOfTxs", str(len(params.transfers)))
    _sub(hdr, "CtrlSum", _money(sum(amounts, Decimal(0))))
    _sub(_sub(hdr, "InitgPty"), "Nm", params.debtor)
    groups = []
    for n, currency in enumerate(sorted({t.currency for t in params.transfers}), 1):
        items = [(i, t) for i, t in enumerate(params.transfers, 1) if t.currency == currency]
        total = sum((amounts[i - 1] for i, _ in items), Decimal(0))
        groups.append(PaymentGroup(currency=currency, transfers=len(items), total=float(total)))
        pmt = _sub(root, "PmtInf")
        _sub(pmt, "PmtInfId", f"PMT-{n}-{currency}")
        _sub(pmt, "PmtMtd", "TRF")
        _sub(pmt, "BtchBookg", "true")
        _sub(pmt, "NbOfTxs", str(len(items)))
        _sub(pmt, "CtrlSum", _money(total))
        _sub(_sub(pmt, "ReqdExctnDt"), "Dt", params.execution_date.isoformat())
        _sub(_sub(pmt, "Dbtr"), "Nm", params.debtor)
        _sub(_sub(_sub(pmt, "DbtrAcct"), "Id"), "IBAN", params.debtor_iban)
        member = _sub(_sub(_sub(pmt, "DbtrAgt"), "FinInstnId"), "ClrSysMmbId")
        _sub(_sub(member, "ClrSysId"), "Cd", "CHBCC")
        _sub(member, "MmbId", str(_iid(params.debtor_iban)))
        for i, t in items:
            tx = _sub(pmt, "CdtTrfTxInf")
            ids = _sub(tx, "PmtId")
            _sub(ids, "InstrId", f"{n}-{i}")
            _sub(ids, "EndToEndId", f"{msg_id[-12:]}-{i}")
            _sub(_sub(tx, "Amt"), "InstdAmt", _money(amounts[i - 1]), Ccy=currency)
            cdtr = _sub(tx, "Cdtr")
            _sub(cdtr, "Nm", t.creditor)
            adr = _sub(cdtr, "PstlAdr")
            _sub(adr, "TwnNm", t.town)
            _sub(adr, "Ctry", t.country)
            _sub(_sub(_sub(tx, "CdtrAcct"), "Id"), "IBAN", t.iban)
            if t.reference or t.message:
                rmt = _sub(tx, "RmtInf")
                if t.message:
                    _sub(rmt, "Ustrd", t.message)
                else:
                    ref = _sub(_sub(rmt, "Strd"), "CdtrRefInf")
                    kind = _sub(_sub(ref, "Tp"), "CdOrPrtry")
                    if t.reference.startswith("RF"):
                        _sub(kind, "Cd", "SCOR")
                    else:
                        _sub(kind, "Prtry", "QRR")
                    _sub(ref, "Ref", t.reference)
    ET.indent(doc)
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(doc, encoding="unicode")
    return PaymentOrderResult(
        xml=xml + "\n",
        file_name=f"pain001-{params.execution_date.isoformat()}.xml",
        message_id=msg_id,
        transfers=len(params.transfers),
        control_sum=float(sum(amounts, Decimal(0))),
        groups=groups,
        execution_date=params.execution_date.isoformat(),
        method="ISO 20022 pain.001.001.09, one payment group per currency, debtor bank "
        "identified by the IID of the debtor's IBAN (clearing system CHBCC)",
        caveats=[
            "Domestic transfers to CH and LI accounts only.",
            "EUR transfers inside Switzerland depend on the bank; the SPS 2026 announce the "
            "end of euroSIC in November 2027.",
            "Check the file in the e-banking before signing it: the bank validates it "
            "against the Swiss Payment Standards and may refuse what this file cannot know "
            "(cut-off times, holidays, limits).",
        ],
        sources=[SPS],
    )


class PaymentOrderVerifyInput(BaseModel):
    request: PaymentOrderRequest
    computed: PaymentOrderResult


def verify(params: PaymentOrderVerifyInput) -> Verification:
    """Reads the generated XML back and compares it with the request, transfer by transfer."""
    upper = params.computed.xml.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:  # same rule as camt.053 statements
        raise ToolError("The XML declares a document type or entities: refused")
    root = ET.fromstring(params.computed.xml.encode())  # noqa: S314 - DOCTYPE refused above
    q = f"{{{NS}}}"
    hdr = root.find(f"{q}CstmrCdtTrfInitn/{q}GrpHdr")
    txs = root.findall(f".//{q}CdtTrfTxInf")
    req = params.request.transfers
    read = [
        (
            Decimal(tx.findtext(f"{q}Amt/{q}InstdAmt") or "0"),
            tx.findtext(f"{q}CdtrAcct/{q}Id/{q}IBAN"),
            tx.findtext(f".//{q}Ref") or tx.findtext(f".//{q}Ustrd") or "",
        )
        for tx in txs
    ]
    wanted = sorted((Decimal(str(t.amount)), t.iban, t.reference or t.message) for t in req)
    groups = root.findall(f".//{q}PmtInf")
    group_sums = all(
        Decimal(g.findtext(f"{q}CtrlSum") or "0")
        == sum(
            (
                Decimal(t.findtext(f"{q}Amt/{q}InstdAmt") or "0")
                for t in g.findall(f"{q}CdtTrfTxInf")
            ),
            Decimal(0),
        )
        for g in groups
    )
    return verification(
        [
            check(
                "transfers",
                len(req),
                int(hdr.findtext(f"{q}NbOfTxs") or 0) if hdr is not None else 0,
                EXACT,
            ),
            check(
                "control_sum",
                sum((Decimal(str(t.amount)) for t in req), Decimal(0)),
                Decimal(hdr.findtext(f"{q}CtrlSum") or "0") if hdr is not None else 0,
                EXACT,
            ),
        ],
        "the generated XML read back: header counts, group sums and every transfer",
        conditions={
            "every transfer written once with its amount, IBAN and reference": sorted(read)
            == wanted,
            "group control sums match their transfers": group_sums,
        },
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "orders.payment_order",
        description="Build a pain.001 payment file (domestic CHF/EUR transfers).",
    )(payment_order)
    registry.tool(
        "orders.verify_payment_order",
        description="Read a pain.001 file back and compare it with the request.",
        kind=ValueKind.VALIDATED,
    )(verify)
