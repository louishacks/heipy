"""Accounting lot 2: closing entries, profit allocation and depreciation pro rata.
Expected values are worked out by hand in the comments (30/360: 30-day months)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.tools import business, closing, default_registry

ROOT = Path(__file__).resolve().parents[1]


def entry(**fields: object) -> closing.ClosingResult:
    req = closing.ClosingRequest.model_validate(fields)
    result = closing.closing_entry(req)
    check = closing.verify_closing_entry(closing.ClosingVerifyInput(request=req, computed=result))
    assert check.consistent
    return result


def allocation(**fields: object) -> closing.AllocationResult:
    req = closing.AllocationRequest.model_validate(fields)
    result = closing.profit_allocation(req)
    check = closing.verify_profit_allocation(
        closing.AllocationVerifyInput(request=req, computed=result)
    )
    assert check.consistent
    return result


# --------------------------------------------------------------------------- accruals


def test_prepaid_insurance_nine_months_after_closing() -> None:
    # 1.10.2026-30.9.2027 = 360 days; after 31.12.2026: 270 -> 12,000 x 270/360 = 9,000
    r = entry(operation="prepaid_expense", amount=12000, period_start="2026-10-01",
              period_end="2027-09-30", closing_date="2026-12-31")  # fmt: skip
    assert (r.result, r.days, r.period_days) == (9000, 270, 360)
    assert r.entry and r.entry.debit.startswith("1300")


def test_accrued_interest_up_to_closing() -> None:
    # 1.8.2026-31.1.2027 = 180 days; up to 31.12.2026: 150 -> 1,800 x 150/180 = 1,500
    r = entry(operation="accrued_expense", amount=1800, period_start="2026-08-01",
              period_end="2027-01-31", closing_date="2026-12-31")  # fmt: skip
    assert (r.result, r.days) == (1500, 150)
    assert r.entry and r.entry.credit.startswith("2300")


def test_deferred_rent_received_in_advance() -> None:
    # rent 3,000 received for 1.12.2026-28.2.2027 (90 days); 60 after closing -> 2,000
    r = entry(operation="deferred_income", amount=3000, period_start="2026-12-01",
              period_end="2027-02-28", closing_date="2026-12-31")  # fmt: skip
    assert r.result == 2000


def test_closing_date_outside_the_period_is_refused() -> None:
    from peritus.errors import ToolError

    with pytest.raises(ToolError):
        closing.closing_entry(closing.ClosingRequest(
            operation="accrued_income", amount=100, period_start="2027-01-01",
            period_end="2027-12-31", closing_date="2026-12-31"))  # fmt: skip


def test_missing_fields_are_named() -> None:
    with pytest.raises(ValueError, match="rate_domestic"):
        closing.ClosingRequest(operation="delcredere", receivables_domestic=1000)
    with pytest.raises(ValueError, match="rate_foreign"):
        closing.ClosingRequest(operation="delcredere", receivables_domestic=1000,
                               rate_domestic=0.05, receivables_foreign=500)  # fmt: skip
    with pytest.raises(ValueError, match="tax_rate"):
        closing.ClosingRequest(operation="tax_provision", profit_before_tax=1000)


# --------------------------------------------------------------------------- delcredere, tax


def test_delcredere_raised_and_released() -> None:
    # 5 % x 80,000 + 10 % x 20,000 = 6,000; booked 4,000 -> +2,000
    r = entry(operation="delcredere", receivables_domestic=80000, rate_domestic=0.05,
              receivables_foreign=20000, rate_foreign=0.10, current_allowance=4000)  # fmt: skip
    assert (r.result, r.new_allowance) == (2000, 6000)
    assert r.entry and r.entry.credit.startswith("1109")
    # 5 % x 40,000 = 2,000; booked 3,000 -> release 1,000
    r = entry(operation="delcredere", receivables_domestic=40000, rate_domestic=0.05,
              current_allowance=3000)  # fmt: skip
    assert r.result == -1000
    assert r.entry and r.entry.debit.startswith("1109") and r.entry.amount == 1000


def test_tax_provision_and_no_tax_on_a_loss() -> None:
    assert entry(operation="tax_provision", profit_before_tax=120000, tax_rate=0.14).result == 16800
    assert entry(operation="tax_provision", profit_before_tax=-5000, tax_rate=0.14).result == 0


# --------------------------------------------------------------------------- profit allocation


def test_five_percent_to_the_legal_reserve() -> None:
    # 5 % x 80,000 = 4,000 (room 50,000 - 10,000); distributable 80,000 - 4,000 = 76,000;
    # WHT 35 % x 40,000 = 14,000
    r = allocation(profit=80000, share_capital=100000, statutory_retained_earnings=10000,
                   dividend=40000)  # fmt: skip
    assert (r.legal_reserve, r.distributable, r.withholding_tax) == (4000, 76000, 14000)
    assert r.dividend_within_limit is True
    assert r.carried_forward_after == 36000  # 80,000 - 4,000 - 40,000


def test_loss_carried_forward_is_offset_first() -> None:
    # (30,000 - 10,000) x 5 % = 1,000; room 10,000 - 9,000 = 1,000; 30,000 - 10,000 - 1,000
    r = allocation(profit=30000, loss_carried_forward=10000, share_capital=20000,
                   statutory_retained_earnings=9000)  # fmt: skip
    assert (r.legal_reserve, r.distributable) == (1000, 19000)


def test_reserve_capped_and_holding_at_twenty_percent() -> None:
    # room 50,000 - 49,000 = 1,000 < 5 % x 50,000 = 2,500
    assert allocation(profit=50000, share_capital=100000,
                      statutory_retained_earnings=49000).legal_reserve == 1000  # fmt: skip
    # holding: cap 20 % x 100,000 = 20,000 already held -> nothing
    assert allocation(profit=50000, share_capital=100000, statutory_capital_reserve=20000,
                      holding=True).legal_reserve == 0  # fmt: skip


def test_dividend_above_the_distributable_amount_is_flagged() -> None:
    # 10,000 x 95 % = 9,500 distributable < 12,000
    r = allocation(profit=10000, share_capital=100000, dividend=12000)
    assert r.distributable == 9500 and r.dividend_within_limit is False
    assert "The dividend exceeds what may be distributed." in r.assumptions


def test_net_dividend_is_grossed_up() -> None:
    # 65,000 / 0.65 = 100,000 gross; tax 35,000
    r = allocation(net_dividend=65000)
    assert (r.result, r.dividend_gross, r.dividend_paid) == (35000, 100000, 65000)


def test_allocation_needs_the_share_capital() -> None:
    with pytest.raises(ValueError):
        closing.AllocationRequest(profit=1000)
    with pytest.raises(ValueError):
        closing.AllocationRequest(profit=1000, share_capital=1, carried_forward=1,
                                  loss_carried_forward=1)  # fmt: skip


# --------------------------------------------------------------------------- depreciation


def depreciation(**fields: object) -> business.DepreciationResult:
    req = business.DepreciationRequest.model_validate(fields)
    result = business.depreciation(req)
    assert business.verify_depreciation(
        business.DepreciationVerifyInput(request=req, computed=result)
    ).consistent
    return result


def test_first_year_pro_rata_declining() -> None:
    # machines 30 %, bought 1.7.2026: 180/360 of 60,000 x 30 % = 9,000;
    # 2027: 51,000 x 30 % = 15,300
    r = depreciation(cost=60000, rate=0.3, acquired="2026-07-01", years=2)
    assert [y.depreciation for y in r.schedule] == [9000, 15300]
    assert r.first_year_share == 0.5


def test_useful_life_straight_line_pro_rata() -> None:
    # 48,000 over 5 years = 9,600 a year; from 1.4.2026: 270/360 -> 7,200 in 2026
    r = depreciation(cost=48000, useful_life=5, acquired="2026-04-01", years=6)
    years = [y.depreciation for y in r.schedule]
    assert years[0] == 7200 and years[1:5] == [9600] * 4 and years[5] == 2400
    assert r.book_value_end == 0


def test_a_given_year_is_the_result() -> None:
    # 90,000 at 20 % from 1.1.2025: 18,000 in 2025, 72,000 x 20 % = 14,400 in 2026
    r = depreciation(cost=90000, rate=0.2, acquired="2025-01-01", year=2026)
    assert r.result == 14400


async def test_skills_run_on_their_examples() -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    for skill, name, value in (
        ("swiss-closing-entries", "insurance-prepaid.json", 9000),
        ("swiss-profit-allocation", "ag-dividend.json", 4000),
    ):
        example = ROOT / "skills" / skill / "examples" / name
        result = await rt.run_skill(skill, json.loads(example.read_text()))
        assert result.status == "success", result.error
        assert result.data and result.data["result"] == value


def test_schemas_match_the_models() -> None:
    for skill, inp, out in (
        ("swiss-closing-entries", closing.ClosingRequest, closing.ClosingResult),
        ("swiss-profit-allocation", closing.AllocationRequest, closing.AllocationResult),
        ("swiss-depreciation", business.DepreciationRequest, business.DepreciationResult),
    ):
        folder = ROOT / "skills" / skill / "schemas"
        assert json.loads((folder / "input.json").read_text()) == inp.model_json_schema()
        assert json.loads((folder / "output.json").read_text()) == out.model_json_schema()
