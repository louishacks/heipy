"""Output layer: letters (PDF), calendar export (.ics), share links, "explain simply"."""

from __future__ import annotations

import base64
import datetime as dt
import io
import re
import zlib
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from peritus import Runtime, SkillRegistry, ics, letter_templates, letters, share
from peritus.api import create_app
from peritus.models import MockAdapter
from peritus.tools import default_registry
from peritus.workflow import SIMPLE_STYLE

SKILLS = Path(__file__).resolve().parents[1] / "skills"

CREDITOR = {"name": "Atelier Dupont Sàrl", "address": ["Rue du Lac 12", "1003 Lausanne"]}
DEBTOR = {"name": "Müller AG", "address": ["Bahnhofstrasse 1", "8001 Zürich"]}
REMINDER = {
    "creditor": CREDITOR,
    "debtor": DEBTOR,
    "place": "Lausanne",
    "date": "2027-03-01",
    "invoice": "2027-014",
    "invoice_date": "2027-01-10",
    "due_date": "2027-02-09",
    "amount": "1250.00",
    "pay_by": "2027-03-15",
}
TERMINATION = {
    "tenants": ["Anna Rossi"],
    "tenant_address": ["Via Nassa 5", "6900 Lugano"],
    "landlord": {"name": "Immobilien Beispiel AG", "address": ["Postfach", "6901 Lugano"]},
    "place": "Lugano",
    "date": "2027-03-01",
    "property": "Via Nassa 5, 6900 Lugano",
    "end_date": "2027-06-30",
}
CONFIRMATION = {
    "company": CREDITOR,
    "counterparty": DEBTOR,
    "auditor": {"name": "Révision Exemple SA", "address": ["Case postale 7", "1002 Lausanne"]},
    "place": "Lausanne",
    "date": "2027-01-20",
    "balance_date": "2026-12-31",
    "balance": "18400.00",
    "account": "D-1042",
    "reply_by": "2027-02-05",
}
LIMITED = {
    "auditor": {"name": "Révision Exemple SA", "address": ["Case postale 7", "1002 Lausanne"]},
    "company": "Atelier Dupont SA",
    "company_address": ["Rue du Lac 12", "1003 Lausanne"],
    "place": "Lausanne",
    "date": "2027-03-20",
    "year_end": "2026-12-31",
    "lead_auditor": "Claire Martin",
}


# ------------------------------------------------------------------ letters


def test_long_dates_and_amounts() -> None:
    d = dt.date(2027, 3, 1)
    assert letters.long_date(d, "fr") == "1er mars 2027"
    assert letters.long_date(d, "de") == "1. März 2027"
    assert letters.long_date(d, "it") == "1º marzo 2027"
    assert letters.long_date(dt.date(2027, 12, 24), "en") == "24 December 2027"
    assert letters.amount(Decimal("1273.25")) == "CHF 1’273.25"
    assert letters.amount(5) == "CHF 5.00"


@pytest.mark.parametrize("lang", ["fr", "de", "it", "en"])
@pytest.mark.parametrize("level", [1, 2, 3])
def test_reminder_every_language_and_level_renders(lang: str, level: int) -> None:
    out = letter_templates.build("payment-reminder", {**REMINDER, "language": lang, "level": level})
    check = letters.check(out.letter)
    assert not check.unknown_citations and not check.unsupported_characters
    cited = {c.article for c in check.citations}
    assert cited == ({"102"} if level == 2 else set())
    assert (out.letter.delivery is not None) == (level >= 2)
    pdf = letters.render_pdf(out.letter)
    assert pdf.startswith(b"%PDF-") and len(pdf) > 1000


def test_reminder_total_is_an_exact_sum_and_interest_waits_for_level_2() -> None:
    values = {**REMINDER, "interest_from": "2027-02-10", "interest": "3.25", "fees": "20",
              "iban": "CH9300762011623852957", "reference": "RF18 5390 0754 7034"}  # fmt: skip
    first = letter_templates.build("payment-reminder", {**values, "level": 1})
    text = first.letter.text()
    assert "104" not in text and "CHF 1’270.00" in text  # fees only
    assert any("level 2" in n for n in first.notes)
    second = letter_templates.build("payment-reminder", {**values, "level": 2})
    text = second.letter.text()
    assert "CHF 1’273.25" in text and "art. 104 al. 1 CO" in text
    assert "CH93 0076 2011 6238 5295 7" in text
    assert {c.article for c in letters.check(second.letter).citations} == {"102", "104"}


def test_reminder_refuses_bad_inputs() -> None:
    with pytest.raises(ValueError):
        letter_templates.build("payment-reminder", {**REMINDER, "iban": "CH00 1234"})
    with pytest.raises(ValueError, match="pay_by"):
        letter_templates.build("payment-reminder", {**REMINDER, "pay_by": "2027-02-01"})
    with pytest.raises(ValueError, match="interest_from"):
        letter_templates.build("payment-reminder", {**REMINDER, "interest": "3"})


@pytest.mark.parametrize("lang", ["fr", "de", "it", "en"])
def test_termination_with_spouse_consent(lang: str) -> None:
    out = letter_templates.build(
        "lease-termination",
        {**TERMINATION, "language": lang, "family_home": True, "spouse": "Luca Bianchi"},
    )
    assert out.letter.signatories == ["Anna Rossi", "Luca Bianchi"]
    assert {c.article for c in letters.check(out.letter).citations} == {"266l", "266m"}
    assert letters.render_pdf(out.letter).startswith(b"%PDF-")


def test_termination_plural_and_checks() -> None:
    out = letter_templates.build(
        "lease-termination", {**TERMINATION, "tenants": ["Anna Rossi", "Marco Rossi"]}
    )
    assert out.letter.paragraphs[0].startswith("Par la présente, nous résilions")
    assert out.letter.sender.name == "Anna Rossi et Marco Rossi"
    assert "266m" not in out.letter.text()
    with pytest.raises(ValueError, match="spouse"):
        letter_templates.build("lease-termination", {**TERMINATION, "family_home": True})
    with pytest.raises(ValueError, match="end_date"):
        letter_templates.build("lease-termination", {**TERMINATION, "end_date": "2027-01-01"})


@pytest.mark.parametrize("lang", ["fr", "de", "it", "en"])
def test_balance_confirmation(lang: str) -> None:
    out = letter_templates.build("balance-confirmation", {**CONFIRMATION, "language": lang})
    text = out.letter.text()
    assert "18’400.00" in text and "Case postale 7, 1002 Lausanne" in text
    assert out.letter.sender.name == "Atelier Dupont Sàrl"
    assert out.letter.signatories == ["Atelier Dupont Sàrl"]
    assert len(re.findall("_{4,}", out.letter.reply_form[-1])) == 2  # place/date, signature
    assert out.letter.text().index(out.letter.closing) < out.letter.text().index("[  ]")
    assert letters.check(out.letter).unsupported_characters == []
    assert letters.render_pdf(out.letter).startswith(b"%PDF-")


def test_balance_confirmation_kinds_and_blank() -> None:
    receivable = letter_templates.build("balance-confirmation", CONFIRMATION).letter.text()
    assert "en notre faveur" in receivable and "pas une demande de paiement" in receivable
    payable = letter_templates.build(
        "balance-confirmation", {**CONFIRMATION, "kind": "payable"}
    ).letter.text()
    assert "en votre faveur" in payable and "demande de paiement" not in payable
    blank = letter_templates.build(
        "balance-confirmation", {**CONFIRMATION, "balance": None, "statement_enclosed": True}
    )
    assert "18’400" not in blank.letter.text() and "Nous confirmons" not in blank.letter.text()
    assert blank.letter.enclosures == ["Relevé des postes ouverts"]
    assert any("blank confirmation" in n for n in blank.notes)
    with pytest.raises(ValueError, match="reply_by"):
        letter_templates.build("balance-confirmation", {**CONFIRMATION, "reply_by": "2027-01-20"})
    with pytest.raises(ValueError, match="balance_date"):
        letter_templates.build(
            "balance-confirmation", {**CONFIRMATION, "balance_date": "2027-02-01"}
        )
    with pytest.raises(ValueError, match="auditor"):
        letter_templates.build(
            "balance-confirmation", {**CONFIRMATION, "auditor": {"name": "Révision SA"}}
        )


@pytest.mark.parametrize("lang", ["fr", "de", "it", "en"])
def test_limited_audit_report(lang: str) -> None:
    out = letter_templates.build("limited-audit-report", {**LIMITED, "language": lang})
    letter = out.letter
    assert {c.article for c in letters.check(letter).citations} == {"729", "729a"}
    assert (
        letter.sender.name == "Révision Exemple SA" and "Atelier Dupont SA" in letter.recipient.name
    )
    assert letter.signatories[0].startswith("Claire Martin, ")
    assert len(letter.enclosures) == 2  # annual accounts and the profit proposal
    assert letters.render_pdf(letter).startswith(b"%PDF-")


def test_limited_audit_report_opinions() -> None:
    plain = letter_templates.build("limited-audit-report", LIMITED).letter
    assert "nous n’avons pas rencontré d’élément" in plain.text()
    assert "réviseur agréé, réviseur responsable" in plain.signatories[0]
    finding = "Le stock n’a pas été inventorié au 31 décembre 2026."
    qualified = letter_templates.build(
        "limited-audit-report",
        {**LIMITED, "opinion": "qualified", "findings": [finding], "bookkeeping": True},
    ).letter
    assert f"– {finding}" in qualified.paragraphs and "À l’exception" in qualified.text()
    assert "collaboré à la tenue de la comptabilité" in qualified.text()
    # German and Italian agree the verb with the subject (accounts alone are singular).
    de = letter_templates.build(
        "limited-audit-report", {**LIMITED, "language": "de", "profit_proposal": False}
    ).letter.text()
    assert "dass die Jahresrechnung nicht Gesetz und Statuten entspricht." in de
    it = letter_templates.build(
        "limited-audit-report",
        {**LIMITED, "language": "it", "opinion": "adverse", "findings": [finding]},
    ).letter.text()
    assert "la proposta d’impiego dell’utile di bilancio non sono conformi" in it
    gmbh = letter_templates.build(
        "limited-audit-report", {**LIMITED, "legal_form": "gmbh", "over_indebted": True}
    )
    assert gmbh.letter.recipient.name.startswith("À l’assemblée des associés de la société")
    assert {c.article for c in letters.check(gmbh.letter).citations} >= {"725b"}
    assert any("729c" in n for n in gmbh.notes)
    with pytest.raises(ValueError, match="findings"):
        letter_templates.build("limited-audit-report", {**LIMITED, "opinion": "adverse"})
    with pytest.raises(ValueError, match="qualified or adverse"):
        letter_templates.build("limited-audit-report", {**LIMITED, "findings": [finding]})
    with pytest.raises(ValueError, match="year end"):
        letter_templates.build("limited-audit-report", {**LIMITED, "date": "2026-12-31"})


def _letter(**changes: object) -> letters.Letter:
    base = letter_templates.build("payment-reminder", REMINDER).letter
    return base.model_copy(update=changes)


def test_render_refuses_unknown_citations_and_unprintable_characters() -> None:
    with pytest.raises(letters.LetterError, match="art. 999z CO"):
        letters.render_pdf(_letter(paragraphs=["Selon l’art. 999z CO, vous payez."]))
    with pytest.raises(letters.LetterError, match=r"U\+2264"):
        letters.render_pdf(_letter(paragraphs=["Montant ≤ 100"]))


def test_long_letters_break_pages() -> None:
    from pypdf import PdfReader

    pdf = letters.render_pdf(_letter(paragraphs=["Lorem ipsum dolor sit amet. " * 40] * 6))
    reader = PdfReader(io.BytesIO(pdf))
    assert len(reader.pages) >= 2
    assert "Lausanne" in reader.pages[0].extract_text()


# ------------------------------------------------------------------ calendar

STAMP = dt.datetime(2026, 12, 7, 22, 0, tzinfo=dt.UTC)


def test_ics_events_alarms_and_escaping() -> None:
    text = ics.to_ics(
        [
            ics.Deadline(title="Décompte TVA T1, 2027", date=dt.date(2027, 5, 31),
                         description="Délai: 60 jours; art. 71 LTVA",
                         source_url="https://www.fedlex.admin.ch/eli/cc/2009/615/fr",
                         reminders_days=[1, 7, 7]),
            ics.Deadline(title="Préavis", date=dt.date(2027, 3, 31), reminders_days=[0]),
        ],
        calendar="Entreprise",
        stamp=STAMP,
    )  # fmt: skip
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in text.replace("\r\n", "")
    assert text.count("BEGIN:VEVENT") == 2 and text.count("BEGIN:VALARM") == 3
    assert "SUMMARY:Décompte TVA T1\\, 2027" in text
    assert "Délai: 60 jours\\; art. 71 LTVA" in text
    assert "DTSTART;VALUE=DATE:20270531\r\nDTEND;VALUE=DATE:20270601" in text
    assert "TRIGGER:-PT159H" in text and "TRIGGER:-PT15H" in text and "TRIGGER:PT9H" in text
    assert "DTSTAMP:20261207T220000Z" in text
    # Sorted by date: the notice comes first.
    assert text.index("Préavis") < text.index("Décompte")
    for line in text.split("\r\n"):
        assert len(line.encode("utf-8")) <= 75


def test_ics_uids_are_stable_and_long_lines_fold() -> None:
    d = ics.Deadline(title="é" * 100, date=dt.date(2027, 1, 31))
    a, b = ics.to_ics([d], stamp=STAMP), ics.to_ics([d], stamp=STAMP)
    assert a == b
    unfolded = a.replace("\r\n ", "")
    assert "SUMMARY:" + "é" * 100 in unfolded


def test_ics_validation() -> None:
    with pytest.raises(ValueError):
        ics.Deadline(title="x", date=dt.date(2027, 1, 1), reminders_days=[-1])
    with pytest.raises(ValueError):
        ics.Deadline(title="x", date=dt.date(2027, 1, 1), source_url="javascript:alert(1)")


# ------------------------------------------------------------------ share


def test_share_round_trip() -> None:
    values = {"operation": "add_vat", "amount": 100, "date": "2026-01-01", "note": "café"}
    token = share.encode("swiss-vat", values, today=dt.date(2026, 12, 7))
    assert token.startswith("p1.") and "=" not in token
    shared = share.decode(token)
    assert shared.skill == "swiss-vat" and shared.values == values
    assert shared.shared_on == dt.date(2026, 12, 7)


def test_share_refuses_tampering_bombs_and_size() -> None:
    for bad in ["", "p1.", "p2.abc", "p1.!!!!", "p1." + "A" * 7000]:
        with pytest.raises(share.ShareError):
            share.decode(bad)
    bomb = base64.urlsafe_b64encode(zlib.compress(b"{" + b" " * 200_000, 9)).decode()
    with pytest.raises(share.ShareError):
        share.decode("p1." + bomb)
    with pytest.raises(share.ShareError):
        share.decode("p1." + base64.urlsafe_b64encode(zlib.compress(b'{"skill":"../x"}')).decode())
    big = {"rows": [f"{i}-{i * 7919 % 104729}" for i in range(5000)]}
    with pytest.raises(share.ShareError):
        share.encode("csv-data-analyzer", big)


# ------------------------------------------------------------------ explain simply


async def test_simple_style_reaches_the_prompt_and_keeps_the_checks() -> None:
    model = MockAdapter()
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), model, retry_delay_s=0)
    values = {"operation": "add_vat", "amount": 100, "date": "2026-01-01"}
    plain = await rt.run_skill("swiss-vat", values)
    simple = await rt.run_skill("swiss-vat", values, style="simple")
    assert plain.status == simple.status == "success"
    prompts = [r.messages[-1].content for r in model.requests]
    assert SIMPLE_STYLE not in prompts[0] and SIMPLE_STYLE in prompts[1]
    assert simple.data == plain.data


# ------------------------------------------------------------------ API


def client(model: MockAdapter | None = None) -> TestClient:
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), model, retry_delay_s=0)
    return TestClient(create_app(rt))


def test_api_letters() -> None:
    c = client()
    names = [t["name"] for t in c.get("/letters").json()]
    assert names == [
        "payment-reminder",
        "lease-termination",
        "balance-confirmation",
        "limited-audit-report",
    ]
    r = c.post("/letters/payment-reminder", json={**REMINDER, "level": 2})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-")
    j = c.post("/letters/lease-termination", params={"format": "json"}, json=TERMINATION).json()
    assert j["letter"]["delivery"] == "Recommandé" and j["notes"]
    assert [x["article"] for x in j["check"]["citations"]] == ["266l"]
    assert c.post("/letters/nope", json={}).status_code == 404
    assert c.post("/letters/payment-reminder", json={"level": 2}).status_code == 422
    letter = _letter(paragraphs=["Art. 999z OR"]).model_dump(mode="json")
    assert c.post("/letters/render", json=letter).status_code == 422
    ok = c.post("/letters/render", json=_letter().model_dump(mode="json"))
    assert ok.status_code == 200 and ok.content.startswith(b"%PDF-")


def test_api_calendar() -> None:
    c = client()
    r = c.post("/calendar", json={"deadlines": [{"title": "TVA", "date": "2027-05-31"}]})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "attachment" in r.headers["content-disposition"] and "BEGIN:VEVENT" in r.text
    assert c.post("/calendar", json={"deadlines": []}).status_code == 422


def test_api_share_recomputes_and_refuses_files() -> None:
    c = client(MockAdapter())
    body = {"skill": "swiss-vat", "operation": "net_tax_rate_method",
            "values": {"turnover_incl_vat": 100000, "net_tax_rate": 6.2, "date": "2026-06-30"}}  # fmt: skip
    made = c.post("/share", json=body).json()
    assert made["inputs"]["net_tax_rate"] == 0.062 and made["fragment"].startswith("share=p1.")
    opened = c.post("/share/open", json={"token": made["token"], "style": "simple"})
    assert opened.status_code == 200, opened.text
    out = opened.json()
    assert out["result"]["data"]["result"] == 6200.0 and out["result"]["sources"]
    assert out["shared_on"] == dt.date.today().isoformat()
    assert c.post("/share/open", json={"token": "p1.xyz"}).status_code == 422
    files = {"skill": "csv-data-analyzer", "values": {}}
    assert c.post("/share", json=files).status_code == 422
    assert c.post("/share", json={"skill": "nope", "values": {}}).status_code == 404


def test_api_run_simple_style() -> None:
    model = MockAdapter()
    c = client(model)
    body = {"operation": "add_vat", "values": {"amount": 100, "date": "2026-01-01"},
            "style": "simple"}  # fmt: skip
    assert c.post("/skills/swiss-vat/run", json=body).status_code == 200
    assert SIMPLE_STYLE in model.requests[-1].messages[-1].content
    body["style"] = "fancy"
    assert c.post("/skills/swiss-vat/run", json=body).status_code == 422


def test_cli_letter(tmp_path: Path) -> None:
    import json

    from typer.testing import CliRunner

    from peritus.cli import app

    values = tmp_path / "v.json"
    values.write_text(json.dumps({**TERMINATION, "language": "de"}), encoding="utf-8")
    out = tmp_path / "k.pdf"
    r = CliRunner().invoke(app, ["letter", "lease-termination", "-i", str(values), "-o", str(out)])
    assert r.exit_code == 0, r.output
    assert out.read_bytes().startswith(b"%PDF-") and "note:" in r.output
    r = CliRunner().invoke(app, ["letter", "nope", "-i", str(values), "-o", str(out)])
    assert r.exit_code != 0
