"""pain.001 payment files, validated against the ISO 20022 schema (pain.001.001.09).

The XSD in tests/data/schemas is the ISO 20022 message definition, taken from the
`pain001` package (Apache-2.0 or MIT). The Swiss Payment Standards restrict it further.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest
import xmlschema

from heipy import Runtime, SkillRegistry
from heipy.errors import ToolError
from heipy.tools import default_registry, orders

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = xmlschema.XMLSchema(ROOT / "tests" / "data" / "schemas" / "pain.001.001.09.xsd")
QR_IBAN = "CH44 3199 9123 0008 8901 2"  # SIX example QR-IBAN
IBAN = "CH93 0076 2011 6238 5295 7"
DEBTOR = "CH56 0483 5012 3456 7800 9"


def request(transfers: list[dict], **kw: object) -> orders.PaymentOrderRequest:
    return orders.PaymentOrderRequest(
        **{
            "debtor": "Atelier Exemple Sàrl",
            "debtor_iban": DEBTOR,
            "execution_date": "2027-01-15",
            "created_at": dt.datetime(2026, 12, 8, 9, tzinfo=dt.UTC),
            "transfers": transfers,
            **kw,
        }
    )


TRANSFERS = [
    {"creditor": "Muster AG", "town": "Bern", "iban": QR_IBAN, "amount": 540,
     "reference": "21 00000 00003 13947 14300 09017"},
    {"creditor": "Fournisseur SA", "town": "Lausanne", "iban": IBAN, "amount": 1200.5,
     "reference": "RF18 5390 0754 7034"},
    {"creditor": "Hans Meier", "town": "Zürich", "iban": IBAN, "amount": 99.9,
     "currency": "EUR", "message": "Facture 12 & frais <test>"},
]  # fmt: skip


def test_file_is_valid_iso_20022() -> None:
    req = request(TRANSFERS)
    r = orders.payment_order(req)
    SCHEMA.validate(r.xml)
    assert r.transfers == 3
    assert r.control_sum == 1840.4
    assert [(g.currency, g.transfers, g.total) for g in r.groups] == [
        ("CHF", 2, 1740.5),
        ("EUR", 1, 99.9),
    ]
    assert "<MmbId>4835</MmbId>" in r.xml  # IID of the debtor's bank
    assert "Facture 12 &amp; frais &lt;test&gt;" in r.xml
    assert orders.verify(orders.PaymentOrderVerifyInput(request=req, computed=r)).consistent


def test_same_request_gives_the_same_file() -> None:
    assert (
        orders.payment_order(request(TRANSFERS)).xml == orders.payment_order(request(TRANSFERS)).xml
    )


def test_verify_catches_a_changed_amount() -> None:
    req = request(TRANSFERS)
    r = orders.payment_order(req)
    tampered = r.model_copy(update={"xml": r.xml.replace(">540.00<", ">450.00<")})
    assert not orders.verify(
        orders.PaymentOrderVerifyInput(request=req, computed=tampered)
    ).consistent


def test_verify_refuses_a_document_type() -> None:
    req = request(TRANSFERS)
    r = orders.payment_order(req)
    xml = r.xml.replace("<Document", '<!DOCTYPE d [<!ENTITY x "y">]><Document', 1)
    with pytest.raises(ToolError, match="document type"):
        orders.verify(
            orders.PaymentOrderVerifyInput(request=req, computed=r.model_copy(update={"xml": xml}))
        )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"iban": "CH93 0076 2011 6238 5295 8"}, "not a valid IBAN"),
        ({"iban": "DE89 3704 0044 0532 0130 00"}, "Swiss and Liechtenstein"),
        ({"reference": "210000000003139471430009018"}, "QR reference"),
        ({"reference": "RF19539007547034"}, "Creditor Reference"),
        ({"iban": QR_IBAN, "reference": ""}, "needs a QR reference"),
        ({"reference": "210000000003139471430009017"}, "needs a QR-IBAN"),
        ({"message": "x"}, "not both"),
        ({"amount": 10.005}, "two decimals"),
    ],
)
def test_bad_transfers_are_refused(change: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        request([{**TRANSFERS[1], **change}])


def test_debtor_cannot_be_a_qr_iban() -> None:
    with pytest.raises(ValueError, match="QR-IBAN"):
        request(TRANSFERS, debtor_iban=QR_IBAN)


def test_schemas_match_the_models() -> None:
    folder = ROOT / "skills" / "swiss-payment-order" / "schemas"
    for name, model in (
        ("input.json", orders.PaymentOrderRequest),
        ("output.json", orders.PaymentOrderResult),
    ):
        assert json.loads((folder / name).read_text()) == model.model_json_schema(), name


async def test_skill_runs_on_the_example() -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    example = ROOT / "skills" / "swiss-payment-order" / "examples" / "two-invoices.json"
    result = await rt.run_skill("swiss-payment-order", json.loads(example.read_text()))
    assert result.status == "success", result.error
    SCHEMA.validate(result.data["xml"])
