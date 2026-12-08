"""camt.053 statements matched to QR-bill invoices (synthetic statement, no real account)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry, documents
from peritus.errors import ToolError
from peritus.tools import bank, default_registry

ROOT = Path(__file__).resolve().parents[1]
XML = (ROOT / "tests" / "data" / "camt053-sample.xml").read_text()
INVOICES = [
    {"reference": "21 00000 00003 13947 14300 09017", "amount": 540, "label": "F-028"},
    {"reference": "RF18539007547034", "amount": 1200, "label": "F-029"},
    {"reference": "RF712348231", "amount": 80, "label": "F-030"},
]


def request(**kw: object) -> bank.ReconcileRequest:
    return bank.ReconcileRequest(**{"statement": XML, "invoices": INVOICES, **kw})


def test_invoices_are_matched_by_reference() -> None:
    r = bank.reconcile(request())
    assert [(s.label, s.status, s.paid) for s in r.invoices] == [
        ("F-028", "paid", 540),
        ("F-029", "partial", 1000),
        ("F-030", "open", 0),
    ]
    assert (r.credits_total, r.debits_total, r.matched_total) == (1840, 194.7, 1540)
    assert r.open_total == 280  # 200 still owed on F-029, 80 on F-030
    assert r.entries == 3  # the pending entry is left out
    assert r.balances_consistent is True  # 1,000 + 1,840 - 194.70 = 2,645.30
    [other] = r.unmatched
    assert (other.amount, other.debtor, other.info) == (300, "Client Sàrl", "Facture 2026-031")
    assert r.account == "CH5604835012345678009"
    assert bank.verify(bank.ReconcileVerifyInput(request=request(), computed=r)).consistent


def test_overpayment() -> None:
    invoices = [{"reference": "RF18539007547034", "amount": 900}]
    [s] = bank.reconcile(request(invoices=invoices)).invoices
    assert (s.status, s.difference) == ("overpaid", 100)


def test_verify_catches_a_dropped_payment() -> None:
    r = bank.reconcile(request())
    tampered = r.model_copy(update={"unmatched": [], "unmatched_total": 0.0})
    assert not bank.verify(
        bank.ReconcileVerifyInput(request=request(), computed=tampered)
    ).consistent


def test_inconsistent_balances_are_flagged() -> None:
    r = bank.reconcile(request(statement=XML.replace("2645.30", "2600.00")))
    assert r.balances_consistent is False
    assert any("closing balance" in c for c in r.caveats)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('<!DOCTYPE x [<!ENTITY a "b">]><Document/>', "document type"),
        (
            f"<!-- {'x' * 5000} --><!DOCTYPE Document SYSTEM 'file:///etc/passwd'><Document/>",
            "document type",
        ),  # fmt: skip
        ("<Document><Other/></Document>", "camt.053"),
        ("not xml", "XML"),
    ],
)
def test_bad_files_are_refused(text: str, message: str) -> None:
    with pytest.raises(ToolError, match=message):
        bank.reconcile(request(statement=text))


def test_a_reference_given_twice_is_refused() -> None:
    with pytest.raises(ValueError, match="twice"):
        request(invoices=[INVOICES[1], {**INVOICES[1], "label": "copy"}])


def test_schemas_match_the_models() -> None:
    folder = ROOT / "skills" / "qr-payment-reconciliation" / "schemas"
    for name, model in (
        ("input.json", bank.ReconcileRequest),
        ("output.json", bank.ReconcileResult),
    ):
        assert json.loads((folder / name).read_text()) == model.model_json_schema(), name


def runtime() -> Runtime:
    return Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)


async def test_skill_runs_on_the_example() -> None:
    example = ROOT / "skills" / "qr-payment-reconciliation" / "examples" / "november.json"
    result = await runtime().run_skill("qr-payment-reconciliation", json.loads(example.read_text()))
    assert result.status == "success", result.error
    assert result.data["open_total"] == 280


async def test_xml_upload_fills_the_statement() -> None:
    doc = documents.read_document("camt053.xml", XML.encode())
    assert doc.kind == "xml"
    draft = await runtime().prefill_document(doc, skill="qr-payment-reconciliation")
    assert draft.values["statement"] == XML
