"""Fixes found by the new-skills benchmark (docs/benchmark-newskills.md)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from peritus.routing import implied_numbers, out_of_scope, pasted_blocks
from peritus.tools.accounts import (
    CapitalCheckRequest,
    CapitalCheckVerifyInput,
    capital_check,
    verify_capital_check,
)
from peritus.tools.closing import ClosingRequest, closing_entry
from peritus.tools.conversion import find_unit
from peritus.tools.ledger import LedgerRequest, summary
from peritus.tools.physics import PhysicsInput
from peritus.tools.symbolic import _infinite
from peritus.tools.vatreturn import VatReturnRequest, vat_return


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("Probabilità di non ricevere nessun ordine?", 0.0),
        ("Une voiture parcourt 150 km en 1 h 30.", 1.5),
        ("2h15 de trajet", 2.25),
        ("gold, silver and bronze among 10 runners", 3.0),
    ],
)
def test_numbers_stated_in_words(text: str, number: float) -> None:
    assert number in implied_numbers(text)


def test_journal_entry_testing_is_an_audit_not_a_booking() -> None:
    assert out_of_scope("Journal entry testing on this export: entries after year end?") is None
    assert out_of_scope("Write the journal entry for this invoice") is not None
    assert out_of_scope("Design a CRISPR guide RNA for TP53") == "gene editing design"


def test_a_question_with_commas_is_not_a_table_row() -> None:
    query = "Mean of the amount column, then the total?\ndate,amount\n2026-05-01,120\n2026-05-02,80"
    assert pasted_blocks(query) == [("table", "date,amount\n2026-05-01,120\n2026-05-02,80")]


def test_vat_return_puts_the_rest_at_the_rate_named() -> None:
    req = VatReturnRequest.model_validate(
        {
            "period_start": "2026-07-01",
            "period_end": "2026-09-30",
            "turnover": 120000,
            "exempt": 20000,
            "rest_at": "normal",
            "input_materials": 3000,
        }
    )
    assert req.normal == 100000 and vat_return(req).result == 5100


def test_interest_accrual_from_loan_and_rate() -> None:
    req = ClosingRequest(
        operation="accrued_expense",
        principal=200000,
        interest_rate=0.025,
        period_start="2026-07-01",
        period_end="2027-06-30",
        closing_date="2026-12-31",
    )
    assert closing_entry(req).result == 2500


def test_ledger_with_debit_and_credit_ignores_an_amount_column_naming_one_of_them() -> None:
    text = "date,description,debit,credit\n2026-03-01,In,,7400\n2026-03-05,Out,2100,\n"
    assert summary(LedgerRequest(text=text, amount_column="credit")).net == 5300


def test_unit_names_with_hyphens_and_infinity_words() -> None:
    assert find_unit("US-Gallonen").key == find_unit("US gallon").key == "gal_us"
    assert [_infinite(t) for t in ("\\infty", "-\\infty", "unendlich", "5")] == [1, -1, 1, 0]


def test_physics_takes_other_letters_and_quantity_names() -> None:
    p = PhysicsInput.model_validate(
        {"formula": "ohm", "known": {"V": {"value": 12}, "current": {"value": 2}}}
    )
    assert set(p.known) == {"U", "I"}


def test_capital_loss_from_figures() -> None:
    req = CapitalCheckRequest(
        share_capital=100000, statutory_retained_earnings=10000, assets=300000, liabilities=260000
    )
    r = capital_check(req)
    assert r.capital_loss and r.capital_loss_shortfall == 15000 and not r.over_indebted
    assert verify_capital_check(CapitalCheckVerifyInput(request=req, computed=r)).consistent
    over = capital_check(
        CapitalCheckRequest(share_capital=20000, assets=100000, liabilities=130000)
    )
    assert over.over_indebted and over.over_indebtedness == 30000
    with pytest.raises(ValidationError):
        CapitalCheckRequest(share_capital=0, assets=1, liabilities=1)
