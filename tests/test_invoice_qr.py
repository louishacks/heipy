"""A PDF bill explained from its Swiss QR Code: decoded from the image, read field by
field, checked against the QR-bill rules and against the invoice's own figures."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fpdf import FPDF
from qrbill import QRBill

from heipy import Runtime, SkillRegistry, documents
from heipy.errors import ToolError
from heipy.tools import default_registry, payments
from heipy.tools.checks import InvoiceInput, check_invoice

pytest.importorskip("zxingcpp")

ROOT = Path(__file__).resolve().parents[1]
# Billing information: the example of the Swico S1 syntax (invoice 10201409 of 12.05.2019).
S1 = "//S1/10/10201409/11/190512/20/1400.000-53/30/106017086/31/180508/32/7.7/40/2:10;0:30"


def bill_pdf(text: str = "Facture 10201409", **kw: object) -> bytes:
    bill = QRBill(
        account="CH44 3199 9123 0008 8901 2",
        creditor={"name": "Robert Schneider AG", "street": "Rue du Lac", "house_num": "1268",
                  "pcode": "2501", "city": "Biel", "country": "CH"},
        amount="1949.75",
        reference_number="21 00000 00003 13947 14300 09017",
        billing_information=S1,
        language="fr",
        **kw,
    )  # fmt: skip
    svg = io.StringIO()
    bill.as_svg(svg, full_page=False)
    pdf = FPDF(format="A4", unit="mm")
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    pdf.text(20, 30, text)
    pdf.image(io.BytesIO(svg.getvalue().encode()), x=0, y=191, w=210)
    return bytes(pdf.output())


def test_payload_is_read_field_by_field() -> None:
    doc = documents.read_document("facture.pdf", bill_pdf())
    [code] = doc.qr_codes
    bill = payments.read_payload(code.text)
    assert (bill.account, bill.amount, bill.currency) == ("CH4431999123000889012", 1949.75, "CHF")
    assert bill.creditor.town == "Biel" and bill.reference_type == "QRR"
    info = bill.billing_info
    assert info is not None
    assert (info.invoice_number, info.invoice_date.isoformat() if info.invoice_date else None) == (
        "10201409",
        "2019-05-12",
    )
    assert info.uid == "CHE-106.017.086" and info.vat_rates == "7.7"


def test_invoice_check_compares_the_qr_code_with_the_invoice() -> None:
    payload = documents.read_document("facture.pdf", bill_pdf()).qr_codes[0].text
    base = {"date": "2026-03-02", "total": 1949.75, "iban": "CH44 3199 9123 0008 8901 2"}
    r = check_invoice(InvoiceInput.model_validate({**base, "qr_payload": payload}))
    status = {c.name: c.status for c in r.checks}
    assert (
        status["qr_bill"] == "ok" and status["qr_amount"] == "ok" and status["qr_account"] == "ok"
    )
    assert r.qr_bill is not None and r.qr_bill.creditor.name == "Robert Schneider AG"
    # The invoice says one thing, its QR code another: both are named, nothing is fixed.
    other = {**base, "total": 1994.75, "iban": "CH93 0076 2011 6238 5295 7", "qr_payload": payload}
    r = check_invoice(InvoiceInput.model_validate(other))
    status = {c.name: c.status for c in r.checks}
    assert status["qr_amount"] == "mismatch" and status["qr_account"] == "mismatch"


def test_not_a_swiss_qr_code() -> None:
    with pytest.raises(ToolError, match="Swiss QR Code"):
        payments.read_payload("https://example.org")


async def test_pdf_prefills_from_the_qr_code_without_a_model() -> None:
    runtime = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    doc = documents.read_document("facture.pdf", bill_pdf())
    draft = await runtime.prefill_document(doc, skill="invoice-check")
    assert draft.values["total"] == 1949.75
    assert draft.values["iban"] == "CH4431999123000889012"
    assert draft.values["date"] == "2019-05-12"  # from the S1 billing information
    assert draft.values["uid"] == "CHE-106.017.086"
    assert {f.location for f in draft.fields} == {"page 1"}
    result = await runtime.run_skill("invoice-check", draft.values)
    assert result.status == "success", result.error


def test_pdf_without_qr_code_has_none() -> None:
    pdf = FPDF(format="A4", unit="mm")
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    pdf.text(20, 30, "Facture sans code QR")
    assert documents.read_document("f.pdf", bytes(pdf.output())).qr_codes == []
