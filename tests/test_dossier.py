"""Closing pre-review of a client file (`heipy.tools.dossier`, skill swiss-closing-prereview).

Expected values are written out by hand from the small file in `tests/data/prereview/`:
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

from heipy import Runtime, SkillRegistry, dossier_export, dossier_files, phrases
from heipy.api import create_app
from heipy.errors import ToolError
from heipy.tools import default_registry, dossier

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "swiss-closing-prereview"
DEMO = ROOT / "tests" / "data" / "prereview"


def demo(**changes: object) -> dossier.DossierRequest:
    values: dict[str, object] = json.loads((SKILL / "examples" / "demo.json").read_text())
    values.update(changes)
    return dossier.DossierRequest.model_validate(values)


def by_check(result: dossier.DossierResult, name: str) -> dossier.Item:
    return next(f for f in result.findings if f.check == name)


def test_example_is_the_small_test_file() -> None:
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


def test_leads_stay_on_the_accounts_of_the_finding() -> None:
    # AHV wages 405'000: wages 412'000 - 405'000 = 7'000, the amount of the depreciation
    # of 31.12.2026 (voucher 1009, accounts 6800 and 1509). That entry books no wage
    # account: it is no lead for the wage difference.
    wages = by_check(dossier.prereview(demo(ahv_wages=405000)), "wage_difference")
    assert wages.amount == 7000
    assert wages.leads == []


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
    assert [q.finding for q in r.questions] == ["F3", "F4", "F5"]  # F2 is booked in January
    assert "8'200.00 higher than the turnover declared" in r.questions[0].text
    assert "7'500.00 higher than the AHV wages" in r.questions[1].text
    assert r.questions[2].text.startswith("4 journal lines look like duplicates")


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
    q = dossier.QUESTIONS["bank_unbooked"].format(
        amount="CHF 2'160.00", date="2026-12-31", text="Bureau Alpha Facture 2026-131"
    )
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
    assert c.get("/static/demo/menuiserie-exemple-sa.zip").status_code == 200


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
        "1 constat(s) critique(s), 5 avertissement(s), 3 question(s) pour le client"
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
    assert full.questions == 3
    assert full.body.startswith("Bonjour,")
    assert "1. Le chiffre d'affaires comptabilisé dépasse de CHF 8'200.00" in full.body
    assert full.body.endswith("Meilleures salutations")
    req.reviews = {"F3": dossier_export.Review(done=True)}
    assert dossier_export.reminder(req).questions == 2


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
        "reviews": {"F3": {"done": True}},
    }
    res = _client().post("/prereview/reminder", json=body)
    assert res.status_code == 200
    assert res.json()["subject"] == "2026 closing: documents and questions"
    assert res.json()["questions"] == 2
    body["reviews"] = {"F42": {"done": True}}
    assert _client().post("/prereview/reminder", json=body).status_code == 422


# ------------------------------------------------------------- sources, explanations, sorting


def test_refs_point_at_the_lines_of_the_documents() -> None:
    r = dossier.prereview(demo())
    journal = (DEMO / "journal-2026.csv").read_text().splitlines()
    statement = (DEMO / "releve-camt053-2026-12.xml").read_text().splitlines()
    unbooked = by_check(r, "bank_unbooked")
    refs = {(x.document, x.line, x.end) for x in unbooked.refs}
    assert ("trial_balance", 3, 3) in refs  # 1020;Banque;84350.00;61200.00
    block = next(x for x in unbooked.refs if x.document == "bank_statement")
    assert statement[block.line - 1].strip() == "<Ntry>"
    assert any("2026-12-31" in x for x in statement[block.line - 1 : block.end])
    for ref in (x for x in unbooked.refs if x.document == "journal"):
        assert journal[ref.line - 1].startswith("1010;2027-01-05;")
    closing = next(x for x in by_check(r, "bank_difference").refs if x.document == "bank_statement")
    assert "CLBD" in "".join(statement[closing.line - 1 : closing.end])


def test_journal_refs_count_blank_lines_before_the_header() -> None:
    r = dossier.prereview(demo(journal="\n\n" + (DEMO / "journal-2026.csv").read_text()))
    journal = ("\n\n" + (DEMO / "journal-2026.csv").read_text()).splitlines()
    for ref in (x for x in by_check(r, "duplicates").refs if x.document == "journal"):
        assert "Facture Fournisseur Bois" in journal[ref.line - 1]


def test_explained_finding_leaves_findings_and_questions() -> None:
    key = by_check(dossier.prereview(demo()), "duplicates").key
    assert key == "duplicates|2000,4200"
    r = dossier.prereview(demo(explanations=[{"key": key, "reason": "not_duplicate"}]))
    assert all(f.check != "duplicates" for f in r.findings)
    assert [f.id for f in r.findings] == [f"F{n}" for n in range(1, len(r.findings) + 1)]
    assert [
        (e.id, e.check, e.explanation.reason if e.explanation else None) for e in r.explained
    ] == [("E1", "duplicates", "not_duplicate")]
    assert len(r.questions) == 2
    assert (
        "Reviewer: 1 finding(s) explained, left out of the findings and the questions."
        in r.assumptions
    )
    assert r.unused_explanations == []


def test_amount_explanation_computes_the_vat_comparison_again() -> None:
    # Booked 1'250'000, declared 1'241'800: 8'200 of exempt turnover closes the gap.
    exempt = {
        "key": "vat_turnover_difference|3000-3899",
        "reason": "exempt_turnover",
        "amount": 8200,
    }
    r = dossier.prereview(demo(explanations=[exempt]))
    assert all(f.check != "vat_turnover_difference" for f in r.findings)
    partial = dict(exempt, amount=5000)
    r = dossier.prereview(demo(explanations=[partial]))
    assert by_check(r, "vat_turnover_difference").amount == 3200


def test_amount_explanation_computes_the_wage_comparison_again() -> None:
    # Wages 412'000 booked, 404'500 declared: a 7'500 bonus outside AHV closes the gap.
    fee = {"key": "wage_difference|5000-5699", "reason": "non_ahv_wages", "amount": 7500}
    r = dossier.prereview(demo(explanations=[fee]))
    assert all(f.check != "wage_difference" for f in r.findings)
    assert r.booked_wages == 412000  # the booked figure itself is unchanged


def test_explanations_that_match_nothing_are_reported() -> None:
    r = dossier.prereview(
        demo(explanations=[{"key": "large_change|9999", "reason": "known_change"}])
    )
    assert r.unused_explanations == ["large_change|9999"]
    assert r.explained == []


def test_amount_goes_with_amount_reasons_only() -> None:
    with pytest.raises(ValueError):
        dossier.Explanation(key="x", reason="exempt_turnover")
    with pytest.raises(ValueError):
        dossier.Explanation(key="x", reason="other", amount=10)


def test_explained_findings_in_the_pdf_and_the_workbook() -> None:
    from openpyxl import load_workbook
    from pypdf import PdfReader

    values = demo(
        explanations=[
            {"key": "large_change|2970", "reason": "known_change", "comment": "Perte 2026"}
        ]
    )
    req = dossier_export.ExportRequest(values=values, lang="fr")
    text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(dossier_export.pdf(req))).pages)
    assert "Constats expliqués" in text and "Variation connue et justifiée (Perte 2026)" in text
    wb = load_workbook(io.BytesIO(dossier_export.xlsx(req)))
    rows = list(wb["Constats expliqués"].iter_rows(min_row=2, values_only=True))
    assert rows[0][0] == "E1" and rows[0][-2:] == ("Variation connue et justifiée", "Perte 2026")


@pytest.mark.parametrize("lang", phrases.LANGS)
def test_reviewer_sentences_have_templates(lang: str) -> None:
    values = demo(
        explanations=[
            {"key": "duplicates|2000,4200", "reason": "not_duplicate"},
            {
                "key": "vat_turnover_difference|3000-3899",
                "reason": "exempt_turnover",
                "amount": 100,
            },
            {"key": "wage_difference|5000-5699", "reason": "non_ahv_wages", "amount": 100},
        ]
    )
    r = dossier.prereview(values)
    missing = [s for s in r.assumptions if phrases.translate(s, lang) is None]
    assert missing == []


def _head(name: str) -> str:
    return (DEMO / name).read_text()[:4000]


def test_sort_dropped_files_by_client_and_year() -> None:
    files = [
        {"path": "Clients/Alpha SA/2026/balance.csv", "head": _head("balance-2026.csv")},
        {"path": "Clients/Alpha SA/2026/journal.csv", "head": _head("journal-2026.csv")},
        {"path": "Clients/Alpha SA/2026/releve.xml", "head": _head("releve-camt053-2026-12.xml")},
        {"path": "Clients/Alpha SA/2025/balance.csv", "head": _head("balance-2026.csv")},
        {"path": "Clients/Beta Sàrl/export.csv", "head": _head("journal-2026.csv")},
        {"path": "Clients/Beta Sàrl/camt.xml", "head": _head("releve-camt053-2026-12.xml")},
        {"path": "Clients/Beta Sàrl/notes.csv", "head": "Nom;Téléphone\nDupont;079"},
    ]
    r = dossier_files.sort(dossier_files.SortRequest.model_validate({"files": files}))
    got = [(g.client, g.year, sorted(g.files)) for g in r.groups]
    assert got == [
        ("Alpha SA", 2026, ["bank_statement", "journal", "trial_balance"]),
        ("Alpha SA", 2025, ["trial_balance"]),
        ("Beta Sàrl", 2026, ["bank_statement", "journal"]),  # year from the statement
    ]
    assert r.unknown == ["Clients/Beta Sàrl/notes.csv"]


def test_sort_files_without_folders() -> None:
    files = [{"path": "balance 2026.csv", "head": _head("balance-2026.csv")}]
    r = _client().post("/prereview/sort", json={"files": files})
    assert r.status_code == 200
    assert r.json()["groups"] == [
        {
            "client": "",
            "year": 2026,
            "files": {"trial_balance": "balance 2026.csv"},
            "extra": [],
            "vat_returns": [],
            "ahv_wages": None,
        }
    ]


def test_question_when_the_missing_line_is_not_booked_later() -> None:
    journal = "\n".join(
        x for x in (DEMO / "journal-2026.csv").read_text().splitlines() if "2027-01-05" not in x
    )
    r = dossier.prereview(demo(journal=journal))
    fid = by_check(r, "bank_unbooked").id
    q = next(q.text for q in r.questions if q.finding == fid)
    assert "CHF 2'160.00 on 2026-12-31 (Bureau Alpha Facture 2026-131)" in q


@pytest.mark.parametrize(
    ("line", "amount"),
    [
        ("200 Total des contre-prestations 298'400.00", 298400.0),
        ("Total der Entgelte 200 298’400.50", 298400.5),
        ("200 Totale delle controprestazioni CHF 1000", 1000.0),
        ("200 Total (art. 39) 298 400.00", None),  # spaces: 39'298'400 or 298'400?
        ("Total 200", None),
        ("Chiffre 205 Prestations 298'400.00", None),
        ("Total 1'200 298'400.00", None),  # 1'200 is not figure 200
    ],
)
def test_figure_200_of_a_vat_return(line: str, amount: float | None) -> None:
    text = f"Décompte TVA\nPériode : 01.01.2026 - 31.03.2026\n{line}\n"
    f = dossier_files.vat_return("t1.pdf", text)
    assert (f.amount if f else None) == amount
    if f:
        assert (f.period, f.line) == ("01.01.2026 - 31.03.2026", line)


def test_two_different_figures_200_are_not_guessed() -> None:
    text = "TVA\n200 Total 100.00\n200 Total 120.00"
    assert dossier_files.vat_return("t1.pdf", text) is None
    assert dossier_files.vat_return("bail.pdf", "200 Loyer 1'000.00") is None


def test_ahv_total_is_the_wages_not_the_contributions() -> None:
    text = "Total des cotisations AVS sur salaires 47'674.00\nTotal des salaires AVS 449'800.00"
    f = dossier_files.ahv_statement("avs.pdf", text)
    assert f is not None and f.amount == 449800
    assert dossier_files.ahv_statement("avs.pdf", "Total cotisations AVS salaires 900.00") is None


def test_sort_groups_returns_and_ignores_type_folders() -> None:
    def pdf(period: str, amount: str) -> str:
        return f"Décompte TVA\n{period}\n200 Total {amount}"

    q1, q2 = "01.01.2026 - 31.03.2026", "01.04.2026 - 30.06.2026"
    files = [
        {"path": "Alpha SA/01 Compta/balance 2026.csv", "head": _head("balance-2026.csv")},
        {"path": "Alpha SA/TVA/b.pdf", "head": pdf(q2, "200.00")},
        {"path": "Alpha SA/TVA/a.pdf", "head": pdf(q1, "100.00")},
        {"path": "Alpha SA/TVA/a copie.pdf", "head": pdf(q1, "100.00")},
        {"path": "Alpha SA/Divers/bail.pdf", "head": "Contrat de bail"},
    ]
    r = dossier_files.sort(dossier_files.SortRequest.model_validate({"files": files}))
    (g,) = r.groups
    assert (g.client, g.year) == ("Alpha SA", 2026)
    assert [v.amount for v in g.vat_returns] == [100, 200]  # in period order, once each
    assert g.extra == ["Alpha SA/TVA/a copie.pdf"]
    assert r.unknown == ["Alpha SA/Divers/bail.pdf"]


def test_read_refuses_what_is_not_a_document() -> None:
    bad = {"file": ("x.xlsx", b"not a workbook")}
    assert _client().post("/prereview/read", files=bad).status_code == 422
