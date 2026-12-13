"""Closing pre-review of a client file (`heipy.tools.dossier`, skill swiss-closing-prereview).

Expected values are written out by hand from the demo file in `web/static/demo/`:
bank 84'350 in the books against 86'510 on the camt.053 statement (difference 2'160, the
customer payment booked on 05.01.2027); turnover 1'250'000 booked against 298'400 +
312'600 + 305'200 + 325'600 = 1'241'800 declared (difference 8'200, invoice 2026-118 of
30.12.2026); wages 362'000 + 50'000 = 412'000 against 404'500 AHV wages (difference 7'500,
the bonus of 20.12.2026); two identical entries of 4'380 on 14.11.2026 (vouchers 1004
and 1005: four lines). Each voucher holds the debit and the credit line of one entry.
The December statement has three lines: -1'450 on 15.12 (voucher 1006, same day), -7'500
on 24.12 (voucher 1007, booked 20.12: 4 days apart) and +2'160 on 31.12, not booked in
the year; that line alone explains the bank difference.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from heipy import Runtime, SkillRegistry, dossier_export, phrases
from heipy.api import WEB_DIR, create_app
from heipy.errors import ToolError
from heipy.tools import default_registry, dossier

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "swiss-closing-prereview"
DEMO = WEB_DIR / "static" / "demo"


def demo(**changes: object) -> dossier.DossierRequest:
    values: dict[str, object] = json.loads((SKILL / "examples" / "demo.json").read_text())
    values.update(changes)
    return dossier.DossierRequest.model_validate(values)


def by_check(result: dossier.DossierResult, name: str) -> dossier.Item:
    return next(f for f in result.findings if f.check == name)


def test_example_is_the_demo_file_of_the_page() -> None:
    ex = json.loads((SKILL / "examples" / "demo.json").read_text())
    assert ex["trial_balance"] == (DEMO / "balance-2026.csv").read_text()
    assert ex["journal"] == (DEMO / "journal-2026.csv").read_text()
    assert ex["bank_statement"] == (DEMO / "releve-camt053-2026-12.xml").read_text()


def test_demo_file_findings_and_leads() -> None:
    r = dossier.prereview(demo())
    assert r.checks_run == ["balance", "bank", "capital", "vat", "payroll", "journal"]
    assert r.checks_skipped == []
    assert (r.critical, r.warnings) == (1, 5)
    assert [f.id for f in r.findings] == [f"F{i}" for i in range(1, len(r.findings) + 1)]

    bank = by_check(r, "bank_difference")
    assert (bank.id, bank.severity, bank.amount) == ("F1", "critical", 2160)
    assert [(lead.voucher, str(lead.date)) for lead in bank.leads] == [
        ("1010", "2027-01-05"),
        ("1010", "2027-01-05"),
    ]
    vat = by_check(r, "vat_turnover_difference")
    assert vat.amount == 8200
    assert {lead.voucher for lead in vat.leads} == {"1008"}
    wages = by_check(r, "wage_difference")
    assert wages.amount == 7500 and r.booked_wages == 412000
    assert {lead.voucher for lead in wages.leads} == {"1007"}
    duplicates = by_check(r, "duplicates")
    assert (duplicates.amount, duplicates.count) == (0, 4)
    assert by_check(r, "after_year_end").count == 2
    assert not any(f.check == "voucher_gaps" for f in r.findings)


def test_bank_reconciliation() -> None:
    r = dossier.prereview(demo())
    b = r.bank_reconciliation
    assert b is not None
    assert (b.account, b.statement_lines, b.ledger_lines, b.matched) == ("1020", 3, 2, 2)
    assert [(x.date, x.amount) for x in b.unbooked] == [("2026-12-31", 2160)]
    assert b.not_on_statement == []
    assert [(g.ledger.voucher, g.days) for g in b.date_gaps] == [("1007", 4)]
    assert b.unexplained == 0
    unbooked = by_check(r, "bank_unbooked")
    assert (unbooked.id, unbooked.amount) == ("F2", 2160)
    assert by_check(r, "bank_date_gaps").count == 1
    assert (
        "Bank: the lines missing on one side explain the whole difference with the statement."
        in r.assumptions
    )


def test_bank_line_booked_but_not_on_the_statement() -> None:
    journal = demo().journal or ""
    journal += "1011;2026-12-28;2000;3200.00;Paiement fournisseur\n1011;2026-12-28;1020;-3200.00;Paiement fournisseur\n"
    r = dossier.prereview(demo(journal=journal))
    b = r.bank_reconciliation
    assert b is not None
    assert [(x.voucher, x.amount) for x in b.not_on_statement] == [("1011", -3200)]
    # statement less books 2'160 = unbooked 2'160 - not on the statement (-3'200) + rest:
    # rest = 2'160 - 5'360 = -3'200 (the trial balance was left as it was)
    assert b.unexplained == -3200
    q = next(q.text for q in r.questions if q.finding == by_check(r, "bank_not_on_statement").id)
    assert q.startswith("The books show a bank movement of CHF 3'200.00 on 2026-12-28")
    # the lines do not explain the difference: the general bank question stays
    assert r.questions[0].finding == "F1"


def test_questions_for_the_client() -> None:
    r = dossier.prereview(demo())
    assert [q.finding for q in r.questions] == ["F2", "F3", "F4", "F5"]
    assert "CHF 2'160.00 on 2026-12-31 (Bureau Alpha Facture 2026-131)" in r.questions[0].text
    assert "8'200.00 higher than the turnover declared" in r.questions[1].text
    assert "7'500.00 higher than the AHV wages" in r.questions[2].text
    assert r.questions[3].text.startswith("4 journal lines look like duplicates")


def test_questions_lower_side() -> None:
    r = dossier.prereview(demo(declared_turnover=[1_260_000], ahv_wages=420_000, journal=None))
    assert "declared to the ESTV is CHF 10'000.00 higher" in by_q(r, "F2")
    assert "AHV wages declared are CHF 8'000.00 higher" in by_q(r, "F3")
    assert r.checks_skipped == ["journal"]
    assert all(not f.leads for f in r.findings)


def by_q(r: dossier.DossierResult, fid: str) -> str:
    return next(q.text for q in r.questions if q.finding == fid)


def test_only_a_trial_balance() -> None:
    r = dossier.prereview(
        dossier.DossierRequest(
            year_end="2026-12-31", trial_balance=(DEMO / "balance-2026.csv").read_text()
        )
    )
    assert r.checks_run == ["balance", "capital"]
    assert r.checks_skipped == ["bank", "vat", "payroll", "journal"]
    assert r.critical == 0 and r.questions == []


def test_verification_recounts() -> None:
    req = demo()
    computed = dossier.prereview(req)
    v = dossier.verify_prereview(dossier.DossierVerifyInput(request=req, computed=computed))
    assert v.consistent
    wrong = computed.model_copy(update={"critical": 0})
    v = dossier.verify_prereview(dossier.DossierVerifyInput(request=req, computed=wrong))
    assert not v.consistent


@pytest.mark.parametrize("lang", phrases.LANGS)
def test_every_sentence_has_a_template(lang: str) -> None:
    r = dossier.prereview(demo()).model_dump(mode="json")
    texts = [r["display"], *r["assumptions"]]
    texts += [f["message"] for f in r["findings"]] + [f["source"] for f in r["findings"]]
    texts += [q["text"] for q in r["questions"]]
    missing = [s for s in texts if phrases.translate(s, lang) is None]
    assert missing == []


def test_french_question_gives_the_date_in_swiss_format() -> None:
    q = dossier.prereview(demo()).questions[0].text
    assert phrases.translate(q, "fr") == (
        "Le relevé bancaire indique CHF 2'160.00 le 31.12.2026 (Bureau Alpha Facture "
        "2026-131), absent de la comptabilité. De quel paiement s'agit-il, et à quelle facture "
        "ou dépense se rapporte-t-il ?"
    )


def test_schemas_are_up_to_date() -> None:
    for name, model in [
        ("input.json", dossier.DossierRequest),
        ("output.json", dossier.DossierResult),
    ]:
        on_disk = json.loads((SKILL / "schemas" / name).read_text())
        assert on_disk == model.model_json_schema(), name


def _client() -> TestClient:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    return TestClient(create_app(rt, public_url="https://heipy.example"))


@pytest.mark.parametrize("lang", ["fr", "de", "it", "en"])
def test_page_in_every_language(lang: str) -> None:
    page = _client().get(f"/{lang}/prereview")
    assert page.status_code == 200
    assert f'<div class="pr-page" id="prereview" data-lang="{lang}">' in page.text
    assert '<script type="module" src="/static/prereview.js"></script>' in page.text


def test_page_is_in_the_sitemap_and_demo_files_are_served() -> None:
    c = _client()
    assert "https://heipy.example/fr/prereview" in c.get("/sitemap.xml").text
    for name in ("balance-2026.csv", "journal-2026.csv", "releve-camt053-2026-12.xml"):
        assert c.get(f"/static/demo/{name}").status_code == 200


def test_run_through_the_api_without_a_model() -> None:
    values = json.loads((SKILL / "examples" / "demo.json").read_text())
    res = _client().post(
        "/skills/swiss-closing-prereview/run",
        json={"values": values, "as_typed": False, "explain": True},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["result"]["data"]["critical"] == 1
    assert body["result"]["answer"] is None
    fr = body["phrases"]["fr"]
    assert fr[body["result"]["data"]["display"]] == (
        "1 constat(s) critique(s), 5 avertissement(s), 4 question(s) pour le client"
    )


# ------------------------------------------------------------- export


def _export(lang: str = "fr", note: str | None = None) -> dossier_export.ExportRequest:
    return dossier_export.ExportRequest(values=demo(), lang=lang, note=note, client="Exemple SA")


@pytest.mark.parametrize("lang", ["fr", "de", "it", "en"])
def test_pdf_note_in_every_language(lang: str) -> None:
    from pypdf import PdfReader

    data = dossier_export.pdf(_export(lang, note="Note de revue: banque à éclaircir."))
    assert data.startswith(b"%PDF")
    text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
    assert "Exemple SA" in text
    assert "F1" in text and "31.12.2026" in text
    assert "banque" in text  # the note is printed as given


def test_pdf_without_note_says_so() -> None:
    from pypdf import PdfReader

    data = dossier_export.pdf(_export("fr"))
    text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
    assert "Aucune note" in text
    assert "Revu par" in text


def test_xlsx_findings_questions_and_bank() -> None:
    from openpyxl import load_workbook

    req = _export("fr")
    result = dossier_export.compute(req)
    wb = load_workbook(io.BytesIO(dossier_export.xlsx(req, result)))
    assert wb.sheetnames[0] == "Constats"
    assert "Banque" in wb.sheetnames
    findings = list(wb["Constats"].iter_rows(min_row=2, values_only=True))
    assert [row[0] for row in findings] == [f.id for f in result.findings]
    questions = list(wb[wb.sheetnames[1]].iter_rows(min_row=2, values_only=True))
    assert [row[0] for row in questions] == [q.finding for q in result.questions]
    assert all(row[2] in ("", None) for row in questions)  # answer column left empty


def test_xlsx_text_never_becomes_a_formula() -> None:
    assert dossier_export._cell("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert dossier_export._cell("-1450") == "'-1450"
    assert dossier_export._cell(-1450.0) == -1450.0


def test_export_through_the_api_keeps_nothing() -> None:
    body = {"values": json.loads(demo().model_dump_json()), "lang": "de", "note": None}
    c = _client()
    pdf = c.post("/prereview/export?format=pdf", json=body)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert 'filename="prereview-2026-12-31.pdf"' in pdf.headers["content-disposition"]
    xlsx = c.post("/prereview/export?format=xlsx", json=body)
    assert xlsx.status_code == 200
    assert xlsx.content[:2] == b"PK"
    assert c.post("/prereview/export?format=doc", json=body).status_code == 422
    body["values"]["trial_balance"] = "nothing useful"
    assert c.post("/prereview/export?format=pdf", json=body).status_code == 422


# ------------------------------------------------------------- reviews and reminder


def test_reviews_are_printed_in_the_pdf_and_the_workbook() -> None:
    from openpyxl import load_workbook
    from pypdf import PdfReader

    reviews = {"F2": dossier_export.Review(done=True, comment="Encaissement du 05.01.2027 vu")}
    req = dossier_export.ExportRequest(values=demo(), lang="fr", reviews=reviews)
    result = dossier_export.compute(req)
    pdf = dossier_export.pdf(req, result)
    text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
    assert f"Constats traités : 1 sur {len(result.findings)}" in text
    assert "Encaissement du 05.01.2027 vu" in text
    wb = load_workbook(io.BytesIO(dossier_export.xlsx(req, result)))
    rows = {row[0]: row for row in wb["Constats"].iter_rows(min_row=2, values_only=True)}
    assert rows["F2"][-2:] == ("Traité", "Encaissement du 05.01.2027 vu")
    assert rows["F1"][-2] == "Ouvert"


def test_reviews_with_an_unknown_finding_are_refused() -> None:
    req = dossier_export.ExportRequest(
        values=demo(), reviews={"F99": dossier_export.Review(done=True)}
    )
    with pytest.raises(ToolError, match="F99"):
        dossier_export.compute(req)


def test_reminder_lists_open_questions_only() -> None:
    req = dossier_export.ExportRequest(values=demo(), lang="fr", client="Exemple SA")
    full = dossier_export.reminder(req)
    assert full.subject == "Exemple SA · Bouclement 2026 : documents et questions"
    assert full.missing == []  # the demo gives every document
    assert full.questions == 4
    assert full.body.startswith("Bonjour,")
    assert "1. Le relevé bancaire indique CHF 2'160.00 le 31.12.2026" in full.body
    assert full.body.endswith("Meilleures salutations")
    req.reviews = {"F2": dossier_export.Review(done=True)}
    assert dossier_export.reminder(req).questions == 3


def test_reminder_asks_for_the_missing_documents() -> None:
    values = dossier.DossierRequest(
        year_end="2026-12-31", trial_balance=(DEMO / "balance-2026.csv").read_text()
    )
    mail = dossier_export.reminder(dossier_export.ExportRequest(values=values, lang="de"))
    assert mail.missing == [
        "Kontoauszug per 31.12.2026 (camt.053-Datei Ihrer Bank)",
        "MWST-Abrechnungen des Geschäftsjahres (Ziffer 200 jeder Abrechnung)",
        "AHV-Jahreslohnbescheinigung",
        "Export des Journals des Geschäftsjahres (CSV)",
    ]
    assert "Bitte senden Sie uns:\n- Kontoauszug per 31.12.2026" in mail.body


def test_reminder_when_nothing_is_missing() -> None:
    reviews = {
        q.finding: dossier_export.Review(done=True) for q in dossier.prereview(demo()).questions
    }
    mail = dossier_export.reminder(
        dossier_export.ExportRequest(values=demo(), lang="it", reviews=reviews)
    )
    assert mail.questions == 0
    assert "Abbiamo ricevuto tutti gli elementi" in mail.body


def test_reminder_through_the_api() -> None:
    body = {
        "values": json.loads(demo().model_dump_json()),
        "lang": "en",
        "reviews": {"F2": {"done": True}},
    }
    res = _client().post("/prereview/reminder", json=body)
    assert res.status_code == 200
    assert res.json()["subject"] == "2026 closing: documents and questions"
    assert res.json()["questions"] == 3
    body["reviews"] = {"F42": {"done": True}}
    assert _client().post("/prereview/reminder", json=body).status_code == 422
