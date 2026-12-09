"""QR-bill PDF: the payment part is drawn, and its QR code decodes to the payload."""

from __future__ import annotations

import io
from pathlib import Path

import pypdfium2 as pdfium
import pytest
import zxingcpp
from fastapi.testclient import TestClient
from pypdf import PdfReader

from heipy import qr_pdf
from heipy.api import create_app
from heipy.errors import ToolError
from heipy.runtime import Runtime
from heipy.skills import SkillRegistry
from heipy.tools import default_registry
from heipy.tools.payments import CheckInput, check

ROOT = Path(__file__).resolve().parents[1]
BILL = {
    "operation": "check",
    "account": "CH44 3199 9123 0008 8901 2",  # SIX example QR-IBAN
    "creditor": {"name": "Atelier Exemple Sàrl", "street": "Rue du Lac",
                 "building_number": "12", "postal_code": "1003", "town": "Lausanne"},
    "amount": 1949.75,
    "reference": "21 00000 00003 13947 14300 09017",
    "debtor": {"name": "Muster AG", "street": "Bahnhofstrasse", "building_number": "1",
               "postal_code": "8001", "town": "Zürich"},
}  # fmt: skip
HEADER = {"title": "Facture 2027-014", "date": "2027-01-15", "lines": ["Réparation, janvier 2027."]}


def decode(pdf: bytes) -> str:
    image = pdfium.PdfDocument(pdf)[0].render(scale=300 / 72).to_pil()
    [code] = zxingcpp.read_barcodes(image)
    return code.text


@pytest.mark.parametrize("language", ["fr", "de", "it", "en"])
def test_qr_code_decodes_to_the_checked_payload(language: str) -> None:
    pdf = qr_pdf.render(qr_pdf.QrPdfRequest(bill=BILL, language=language, header=HEADER))
    payload = check(CheckInput.model_validate(BILL)).payload
    assert payload is not None
    assert decode(pdf).replace("\r\n", "\n").strip() == payload.replace("\r\n", "\n").strip()


def test_page_text() -> None:
    pdf = qr_pdf.render(qr_pdf.QrPdfRequest(bill=BILL, header=HEADER))
    text = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    for words in ("Facture 2027-014", "15 janvier 2027", "Montant à payer", "Section paiement",
                  "Récépissé", "CH44 3199 9123 0008 8901 2", "21 00000 00003 13947 14300 09017"):  # fmt: skip
        assert words in text, words


def test_payment_part_only_and_open_amount() -> None:
    pdf = qr_pdf.render(qr_pdf.QrPdfRequest(bill={**BILL, "amount": None}))
    assert "Facture" not in PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert "\n\n1949.75" not in decode(pdf)


def test_invalid_data_is_refused() -> None:
    with pytest.raises(ToolError, match="iban"):
        qr_pdf.render(qr_pdf.QrPdfRequest(bill={**BILL, "account": "CH4431999123000889013"}))


def test_unprintable_character_is_refused() -> None:
    header = {**HEADER, "lines": ["Prix ≈ 100"]}
    with pytest.raises(ToolError, match="U\\+2248"):
        qr_pdf.render(qr_pdf.QrPdfRequest(bill=BILL, header=header))


def test_api_returns_a_pdf() -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    c = TestClient(create_app(rt))
    r = c.post("/qr-bill/pdf", json={"bill": BILL, "language": "de", "header": HEADER})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert c.post("/qr-bill/pdf", json={"bill": {**BILL, "reference": "1"}}).status_code == 422
