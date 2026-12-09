"""invoice-check and payslip-check: recomputing a PDF invoice or payslip, and PDF tables."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fpdf import FPDF
from pydantic import ValidationError

from peritus import Runtime, SkillRegistry
from peritus.documents import deterministic_fill, read_document
from peritus.errors import ToolError
from peritus.tools import default_registry
from peritus.tools.checks import (
    InvoiceInput,
    InvoiceResult,
    PayslipInput,
    PayslipResult,
    check_invoice,
    check_payslip,
)

pytest.importorskip("pdfplumber")

ROOT = Path(__file__).resolve().parents[1]
SKILLS = SkillRegistry.discover(ROOT / "skills")
MODELS = {
    "invoice-check": (InvoiceInput, InvoiceResult),
    "payslip-check": (PayslipInput, PayslipResult),
}
UID = "CHE-116.281.710"


@pytest.mark.parametrize("skill", sorted(MODELS))
def test_schemas_match_the_tool_models(skill: str) -> None:
    for name, model in zip(("input.json", "output.json"), MODELS[skill], strict=True):
        on_disk = json.loads((ROOT / "skills" / skill / "schemas" / name).read_text("utf-8"))
        assert on_disk == model.model_json_schema(), name


@pytest.mark.parametrize("skill", sorted(MODELS))
async def test_examples_run_without_a_model(skill: str) -> None:
    runtime = Runtime(SKILLS, default_registry(), None, retry_delay_s=0)
    for example in (ROOT / "skills" / skill / "examples").glob("*.json"):
        result = await runtime.run_skill(skill, json.loads(example.read_text("utf-8")))
        assert result.status == "success", result.error
        assert result.data["all_ok"] is True
        assert result.sources


def invoice(**values: object) -> InvoiceResult:
    return check_invoice(InvoiceInput.model_validate({"date": "2026-03-15", **values}))


def by_name(result: InvoiceResult | PayslipResult) -> dict[str, str]:
    return {c.name: c.status for c in result.checks}


def test_invoice_with_two_rates() -> None:
    # 200 x 8.1 % = 16.20; 100 x 2.6 % = 2.60; 300 + 18.80 = 318.80
    r = invoice(subtotal=300, vat_total=18.8, total=318.8, uid=f"{UID} MWST",
                vat_lines=[{"rate": 0.081, "net": 200, "vat": 16.2},
                           {"rate": 0.026, "net": 100, "vat": 2.6}])  # fmt: skip
    assert r.all_ok and r.expected_vat == 18.8 and r.expected_total == 318.8
    assert by_name(r) == {"vat_1": "ok", "vat_2": "ok", "subtotal": "ok", "vat_total": "ok",
                          "total": "ok", "uid": "ok"}  # fmt: skip


def test_invoice_errors_are_named_not_fixed() -> None:
    old_rate = invoice(subtotal=500, vat_lines=[{"rate": 0.077, "vat": 38.5}], total=538.5)
    assert by_name(old_rate)["rate_1"] == "invalid"
    assert by_name(old_rate)["uid"] == "missing"  # VAT charged without a VAT number
    assert old_rate.rates_in_force == {"normal": 0.081, "reduced": 0.026, "accommodation": 0.038}
    wrong = invoice(subtotal=1000, vat_lines=[{"rate": 0.081, "vat": 80}], total=1080, uid=UID)
    vat = next(c for c in wrong.checks if c.name == "vat_1")
    assert (vat.status, vat.expected, vat.difference) == ("mismatch", 81.0, -1.0)
    assert by_name(wrong)["total"] == "ok"  # 1000 + 80 is what the invoice says
    assert by_name(wrong)["uid"] == "info"  # valid, but without MWST/TVA/IVA


def test_five_centime_rounding_is_accepted() -> None:
    r = invoice(subtotal=123.45, vat_lines=[{"rate": 0.081, "vat": 10.0}], total=133.45,
                uid=f"{UID} TVA")  # 123.45 x 8.1 % = 9.999...  # fmt: skip
    assert r.all_ok


def test_uid_and_iban_check_digits() -> None:
    r = invoice(total=100, items=[100], uid="CHE-116.281.711", iban="CH93 0076 2011 6238 5295 8")
    assert by_name(r)["uid"] == "invalid" and by_name(r)["iban"] == "invalid"
    qr = invoice(total=100, items=[100], iban="CH44 3199 9123 0008 8901 2")
    assert qr.qr_iban is True and by_name(qr)["iban"] == "ok"


def test_rates_before_2018_are_refused() -> None:
    with pytest.raises(ToolError, match="pinned from 2018"):
        invoice(date="2017-12-31", total=100)


def payslip(**values: object) -> PayslipResult:
    return check_payslip(PayslipInput.model_validate({"year": 2026, **values}))


def test_payslip_contributions_and_net() -> None:
    # 6000 x 5.3 % = 318; 6000 x 1.1 % = 66; 6000 - 318 - 66 - 250.50 + 215 = 5580.50
    r = payslip(gross=6000, ahv_iv_eo=318, alv=66, allowances=215, net=5580.5,
                other_deductions=[{"label": "LPP", "amount": 250.5}])  # fmt: skip
    assert r.all_ok and r.deductions_total == 634.5
    assert by_name(r)["plan_specific"] == "info"
    wrong = payslip(gross=5000, ahv_iv_eo=275, alv=55, net=4670)
    assert by_name(wrong) == {"ahv_iv_eo": "mismatch", "alv": "ok", "net": "ok"}


def test_payslip_above_the_alv_ceiling() -> None:
    r = payslip(gross=15000, ahv_iv_eo=795, alv=135.85, net=14069.15)
    assert r.all_ok and r.alv_monthly_ceiling == 12350 and by_name(r)["alv_ceiling"] == "info"
    with pytest.raises(ToolError):
        payslip(year=2024, gross=1, alv=0.01, net=1)


def test_payslip_needs_a_deduction_and_computes_the_net_when_none_is_given() -> None:
    with pytest.raises(ValidationError):
        payslip(gross=5200, net=5200)
    r = payslip(
        gross=7200, ahv_iv_eo=381.6, alv=79.2, other_deductions=[{"label": "LPP", "amount": 300}]
    )
    assert r.expected_net == 6439.2 and by_name(r)["net"] == "info"


def statement_pdf() -> bytes:
    """A bank statement over two pages, its rows in a ruled table."""
    pdf = FPDF()
    pdf.set_font("Helvetica", size=10)
    rows = [("2026-01-05", "Migros", "-120.50"), ("2026-01-25", "Salaire", "5200.00"),
            ("2026-02-03", "Loyer", "-1800.00")]  # fmt: skip
    for page in (rows[:2], rows[2:]):
        pdf.add_page()
        pdf.cell(0, 8, "Releve de compte", new_x="LMARGIN", new_y="NEXT")
        for row in [("Date", "Texte", "Montant"), *page]:
            for cell in row:
                pdf.cell(50, 8, cell, border=1)
            pdf.ln()
    return bytes(pdf.output())


def test_pdf_tables_reach_a_csv_skill() -> None:
    doc = read_document("releve.pdf", statement_pdf())
    assert doc.kind == "pdf" and len(doc.tables) == 2
    skill = SKILLS.get("accounting-export-summary")
    fill = deterministic_fill(skill, doc)
    assert fill is not None
    assert fill.values["text"] == (
        "Date,Texte,Montant\n2026-01-05,Migros,-120.50\n2026-01-25,Salaire,5200.00\n"
        "2026-02-03,Loyer,-1800.00\n"
    )
    assert "tables of the PDF" in (fill.fields[0].evidence or "")
