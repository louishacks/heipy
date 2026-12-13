"""Fixes found by the new-skills benchmark (docs/benchmark-newskills.md)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from heipy.routing import implied_numbers, out_of_scope, pasted_blocks
from heipy.tools.accounts import (
    CapitalCheckRequest,
    CapitalCheckVerifyInput,
    capital_check,
    verify_capital_check,
)
from heipy.tools.closing import ClosingRequest, closing_entry
from heipy.tools.conversion import find_unit
from heipy.tools.ledger import LedgerRequest, summary
from heipy.tools.physics import PhysicsInput
from heipy.tools.symbolic import _infinite
from heipy.tools.vatreturn import VatReturnRequest, vat_return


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


async def test_a_skill_that_leaves_values_unused_gives_way_to_one_that_uses_them() -> None:
    import datetime as dt
    import json
    from pathlib import Path

    from heipy import SkillRegistry
    from heipy.models import MockAdapter, ModelRequest
    from heipy.routing import Router

    skills = SkillRegistry.discover(Path(__file__).parents[1] / "skills").list()
    query = (
        "Ma fiche de salaire 2026 : brut 7'200.00, AVS/AI/APG 381.60, AC 79.20, "
        "LPP 300.00. Quel salaire net devrais-je recevoir ?"
    )
    payslip = {
        "year": 2026,
        "gross": 7200,
        "ahv_iv_eo": 381.6,
        "alv": 79.2,
        "other_deductions": [{"label": "LPP", "amount": 300}],
    }
    picks = iter(["swiss-payroll", "payslip-check"])
    payroll = {"gross_salary": 7200, "period": "month", "year": 2026}

    def reply(request: ModelRequest) -> str:
        text = request.messages[-1].content
        if "name of the skill" in text:
            return next(picks)
        return json.dumps(payslip if "ahv_iv_eo" in str(request) else payroll)

    model = MockAdapter(reply)
    d = await Router(model, today=dt.date(2026, 12, 9)).route(query, skills)
    assert d.status == "ready" and d.skill == "payslip-check", d.steps
    assert d.inputs is not None and d.inputs["gross"] == 7200


def test_more_fixes_after_the_rerun() -> None:

    from heipy.tools import symbolic
    from heipy.tools.accounts import TrialBalanceRequest, read

    # one unknown asked of a fully determined system
    r = symbolic._solve({"equations": ["2x + 3y = 12", "x - y = 1"], "unknowns": ["y"]})
    assert {s["variable"]: s["decimal"] for s in r["solutions"]} == {"x": 3.0, "y": 2.0}
    # P and U given to Ohm's law: electric power is the formula with those letters
    p = PhysicsInput.model_validate(
        {"formula": "ohm", "known": {"P": {"value": 60}, "V": {"value": 230}}, "unknown": "I"}
    )
    assert p.formula == "electric_power"
    t = PhysicsInput.model_validate(
        {"formula": "speed", "known": {"d": {"value": 150}, "t": {"value": 1, "unit": "h 30 min"}}}
    )
    assert t.known["t"].value == 1.5 and t.known["t"].unit == "h"
    assert 90 in implied_numbers("150 km en 1 h 30")
    # bounds written as numbers
    assert (
        symbolic.IntegralInput(operation="integral", expression="x", lower=0, upper=2.5).upper
        == "2.5"
    )
    # capital amounts read without their sign
    c = CapitalCheckRequest(share_capital=-100000, assets=300000, liabilities=-260000)
    assert c.share_capital == 100000 and c.liabilities == 260000
    # a balance column named after the debit side, with a credit column: debit - credit
    tb = "Konto;Bezeichnung;Soll;Haben\n1020;Bank;1000;0\n2800;Kapital;0;1000\n"
    rows = read(TrialBalanceRequest(text=tb, balance_column="Soll")).accounts
    assert [a.balance for a in rows] == [1000, -1000]


async def test_the_best_ranked_skill_never_gives_way() -> None:
    import json
    from pathlib import Path

    from heipy import SkillRegistry
    from heipy.models import MockAdapter, ModelRequest
    from heipy.routing import Router

    skills = SkillRegistry.discover(Path(__file__).parents[1] / "skills").list()
    # Input tax left out by the model: swiss-vat-return is ranked first, so the request
    # asks for clarification instead of trying the VAT reconciliation, which would use 6000.
    query = (
        "Rendiconto IVA 2° trimestre 2026: cifra d'affari 200'000, tutta all'aliquota "
        "ridotta; imposta precedente 6'000. Importo da pagare?"
    )
    ret = {
        "period_start": "2026-04-01",
        "period_end": "2026-06-30",
        "turnover": 200000,
        "reduced": 200000,
    }
    rec = {
        "year_end": "2026-06-30",
        "booked_turnover": 200000,
        "declared_turnover": [200000],
        "booked_input_tax": 6000,
    }

    def reply(request: ModelRequest) -> str:
        if "name of the skill" in request.messages[-1].content:
            return "swiss-vat-return"
        return json.dumps(rec if "booked_turnover" in str(request) else ret)

    d = await Router(MockAdapter(reply)).route(query, skills)
    assert d.candidates[0] == "swiss-vat-return"
    assert d.status == "needs_clarification" and d.skill == "swiss-vat-return"
