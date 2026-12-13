"""QR-bill as an A4 PDF: an optional invoice header and the payment part at the bottom.

The data is checked first by `tools.payments.check` (IBAN, references, addresses); the
payment part and receipt (210 x 105 mm, Swiss QR Code with the Swiss cross) are drawn by
the `qrbill` library as SVG, then placed on the page by fpdf2. Nothing is sent anywhere:
the person prints the PDF or attaches it to an email.
"""

from __future__ import annotations

import datetime as dt
import io
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from heipy.errors import ToolError
from heipy.letters import ENCODING, amount, long_date
from heipy.tools.payments import Address, CheckInput, check, qr_bill

Language = Literal["fr", "de", "it", "en"]
Line = Annotated[str, Field(max_length=200)]
A4_HEIGHT = 297.0
MARGIN = 20.0

WORDS: dict[str, dict[str, str]] = {
    "fr": {
        "invoice": "Facture",
        "total": "Montant à payer",
        "open": "Montant libre",
        "colon": " :",
    },
    "de": {
        "invoice": "Rechnung",
        "total": "Zu zahlender Betrag",
        "open": "Betrag offen",
        "colon": ":",
    },
    "it": {
        "invoice": "Fattura",
        "total": "Importo da pagare",
        "open": "Importo libero",
        "colon": ":",
    },
    "en": {"invoice": "Invoice", "total": "Amount due", "open": "Open amount", "colon": ":"},
}


class InvoiceHeader(BaseModel):
    """Optional text above the payment part. Without it the page holds the payment part only."""

    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, Field(max_length=120)] = Field(
        default="", description="E.g. 'Facture 2027-014'. Default: the word 'invoice'."
    )
    date: dt.date | None = None
    lines: Annotated[list[Line], Field(max_length=25)] = Field(
        default_factory=list, description="Free lines: what is invoiced, terms of payment."
    )


class QrPdfRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bill: CheckInput
    language: Language = "fr"
    header: InvoiceHeader | None = None


def _address(a: Address) -> list[str]:
    street = " ".join(p for p in (a.street, a.building_number) if p)
    return [a.name, *([street] if street else []), f"{a.postal_code} {a.town}".strip()]


def _printable(text: str) -> str:
    try:
        text.encode(ENCODING)
    except UnicodeEncodeError as exc:
        bad = text[exc.start]
        raise ToolError(f"Character U+{ord(bad):04X} cannot be printed in the PDF") from exc
    return text


def render(req: QrPdfRequest) -> bytes:
    """A4 PDF with the QR-bill payment part. Raises ToolError when the data is invalid."""
    from fpdf import FPDF

    result = check(req.bill)
    if not result.valid:
        raise ToolError("The QR-bill data is invalid: " + result.display)
    svg = io.StringIO()
    qr_bill(req.bill, req.language).as_svg(svg, full_page=False)
    pdf = FPDF(format="A4", unit="mm")
    pdf.core_fonts_encoding = ENCODING
    pdf.set_creator("Heipy")
    pdf.set_margins(MARGIN, 20, MARGIN)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    if req.header is not None:
        _header(pdf, req)
    # The SVG is 210 mm wide; its height (about 106 mm with the cut line) sits on the bottom.
    image = pdf.image(io.BytesIO(svg.getvalue().encode()), x=0, w=210, y=A4_HEIGHT - 106)
    if abs(image.rendered_height - 106) > 1:
        raise ToolError(f"Unexpected payment part height {image.rendered_height:.1f} mm")
    pdf.set_title(_printable(req.header.title if req.header and req.header.title else "QR-bill"))
    return bytes(pdf.output())


def _header(pdf: object, req: QrPdfRequest) -> None:
    from fpdf import FPDF

    assert isinstance(pdf, FPDF) and req.header is not None
    words, h, bill = WORDS[req.language], req.header, req.bill
    pdf.set_font("Helvetica", size=9)
    pdf.set_xy(MARGIN, 20)
    for line in _address(bill.creditor):
        pdf.cell(80, 4.2, _printable(line), new_x="LMARGIN", new_y="NEXT")
    if bill.debtor is not None:
        pdf.set_font("Helvetica", size=11)
        pdf.set_xy(118, 50)
        for line in _address(bill.debtor):
            pdf.set_x(118)
            pdf.cell(80, 5.2, _printable(line), new_x="LMARGIN", new_y="NEXT")
    y = 85.0
    if h.date is not None:
        pdf.set_font("Helvetica", size=11)
        pdf.set_xy(118, y)
        pdf.cell(80, 5.2, long_date(h.date, req.language))
    pdf.set_xy(MARGIN, y + 12)
    pdf.set_font("Helvetica", style="B", size=13)
    pdf.cell(170, 7, _printable(h.title or words["invoice"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", size=11)
    for line in h.lines:
        pdf.multi_cell(170, 5.2, _printable(line), new_x="LMARGIN", new_y="NEXT")
        if pdf.get_y() > A4_HEIGHT - 106 - 20:
            raise ToolError("The invoice text is too long for the space above the payment part")
    pdf.ln(4)
    pdf.set_font("Helvetica", style="B", size=11)
    due = (
        f"{words['total']}{words['colon']} {amount(bill.amount, bill.currency)}"
        if bill.amount is not None
        else words["open"]
    )
    pdf.cell(170, 6, due)
