"""Closing pre-review of a client file (`heipy.tools.dossier`, skill swiss-closing-prereview).

Expected values are written out by hand from the demo file in `web/static/demo/`:
bank 84'350 in the books against 86'510 on the camt.053 statement (difference 2'160, the
customer payment booked on 05.01.2027); turnover 1'250'000 booked against 298'400 +
312'600 + 305'200 + 325'600 = 1'241'800 declared (difference 8'200, invoice 2026-118 of
30.12.2026); wages 362'000 + 50'000 = 412'000 against 404'500 AHV wages (difference 7'500,
the bonus of 20.12.2026); two identical entries of 4'380 on 14.11.2026 (vouchers 1004
and 1005: four lines). Each voucher holds the debit and the credit line of one entry.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from heipy import Runtime, SkillRegistry, phrases
from heipy.api import WEB_DIR, create_app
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
    assert (r.critical, r.warnings) == (1, 4)
    assert [f.id for f in r.findings] == [f"F{i}" for i in range(1, len(r.findings) + 1)]

    bank = by_check(r, "bank_difference")
    assert (bank.id, bank.severity, bank.amount) == ("F1", "critical", 2160)
    assert [(lead.voucher, str(lead.date)) for lead in bank.leads] == [
        ("1009", "2027-01-05"),
        ("1009", "2027-01-05"),
    ]
    vat = by_check(r, "vat_turnover_difference")
    assert vat.amount == 8200
    assert {lead.voucher for lead in vat.leads} == {"1007"}
    wages = by_check(r, "wage_difference")
    assert wages.amount == 7500 and r.booked_wages == 412000
    assert {lead.voucher for lead in wages.leads} == {"1006"}
    duplicates = by_check(r, "duplicates")
    assert (duplicates.amount, duplicates.count) == (0, 4)
    assert by_check(r, "after_year_end").count == 2
    assert not any(f.check == "voucher_gaps" for f in r.findings)


def test_questions_for_the_client() -> None:
    r = dossier.prereview(demo())
    assert [q.finding for q in r.questions] == ["F1", "F2", "F3", "F4"]
    assert "CHF 2'160.00" in r.questions[0].text and "2026-12-31" in r.questions[0].text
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
        "Le compte bancaire 1020 diffère du relevé au 31.12.2026 de CHF 2'160.00. Merci de "
        "nous envoyer les relevés de décembre et de janvier et de nous signaler tout paiement "
        "reçu ou effectué autour de la clôture."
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
        "1 constat(s) critique(s), 4 avertissement(s), 4 question(s) pour le client"
    )
