"""Financial primitives, checked against values computed by hand from textbook formulas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from peritus.errors import InputValidationError
from peritus.tools import default_registry
from peritus.tools.finance import CalculateInput, VerifyInput, calculate, verify


def calc(**payload):
    return calculate(CalculateInput.model_validate(payload))


def test_compound_interest_annual() -> None:
    r = calc(operation="compound_interest", principal=10_000, annual_rate=0.05, years=20)
    assert r.result == 26_532.98
    assert r.details["interest_earned"] == 16_532.98
    assert r.unit == "CHF"
    assert len(r.schedule) == 20
    assert r.schedule[0].balance == 10_500.00 and r.schedule[-1].balance == 26_532.98


def test_compound_interest_monthly() -> None:
    r = calc(
        operation="compound_interest",
        principal=10_000,
        annual_rate=0.05,
        years=20,
        compounding_per_year=12,
    )
    assert r.result == 27_126.40


def test_compound_interest_zero_rate_and_fractional_years() -> None:
    r = calc(operation="compound_interest", principal=1_000, annual_rate=0, years=2.5)
    assert r.result == 1_000.00 and len(r.schedule) == 2


def test_future_value_with_monthly_savings() -> None:
    end = calc(
        operation="future_value",
        present_value=0,
        annual_rate=0.06,
        years=10,
        periodic_payment=100,
        payments_per_year=12,
    )
    begin = calc(
        operation="future_value",
        present_value=0,
        annual_rate=0.06,
        years=10,
        periodic_payment=100,
        payments_per_year=12,
        payment_timing="begin",
    )
    assert end.result == 16_387.93
    assert begin.result == 16_469.87
    assert end.details["total_contributions"] == 12_000.00
    assert end.schedule == []  # yearly balances only shown without payments


def test_future_value_zero_rate() -> None:
    r = calc(
        operation="future_value", present_value=500, annual_rate=0, years=3, periodic_payment=100
    )
    assert r.result == 800.00


def test_present_value() -> None:
    r = calc(operation="present_value", future_value=10_000, annual_rate=0.05, years=10)
    assert r.result == 6_139.13
    assert r.details["discount"] == 3_860.87


def test_present_value_negative_is_explained() -> None:
    r = calc(
        operation="present_value", future_value=100, annual_rate=0.05, years=5, periodic_payment=100
    )
    assert r.result < 0
    assert any("payments alone exceed" in a for a in r.assumptions)


def test_inflation_purchasing_power_and_future_cost() -> None:
    pp = calc(operation="inflation_adjustment", amount=1_000, annual_inflation_rate=0.02, years=10)
    fc = calc(
        operation="inflation_adjustment",
        amount=1_000,
        annual_inflation_rate=0.02,
        years=10,
        direction="future_cost",
    )
    assert pp.result == 820.35
    assert fc.result == 1_218.99
    assert fc.details["average_annual_inflation"] == pytest.approx(0.02)


def test_inflation_with_yearly_rates() -> None:
    r = calc(
        operation="inflation_adjustment",
        amount=1_000,
        yearly_rates=[0.01, 0.02, 0.03],
        direction="future_cost",
    )
    assert r.result == 1_061.11
    assert r.details["cumulative_inflation"] == pytest.approx(0.061106)


def test_growth_rate() -> None:
    cagr = calc(operation="growth_rate", start_value=100, end_value=150, years=5)
    total = calc(operation="growth_rate", start_value=100, end_value=150)
    assert cagr.result == 0.0844717712 and cagr.unit == "ratio"
    assert total.result == 0.5 and total.details["cagr"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"operation": "compound_interest", "principal": 1000, "annual_rate": 5, "years": 10},
        {"operation": "compound_interest", "principal": -1, "annual_rate": 0.05, "years": 10},
        {"operation": "compound_interest", "principal": 1, "annual_rate": 0.05, "years": 0},
        {
            "operation": "compound_interest",
            "principal": 1,
            "annual_rate": 0.05,
            "years": 1,
            "unknown": 1,
        },
        {"operation": "inflation_adjustment", "amount": 1, "annual_inflation_rate": 0.02},
        {
            "operation": "inflation_adjustment",
            "amount": 1,
            "years": 2,
            "yearly_rates": [0.1],
            "annual_inflation_rate": 0.02,
        },
        {"operation": "growth_rate", "start_value": 0, "end_value": 5},
        {"operation": "mortgage", "principal": 1},
        {
            "operation": "compound_interest",
            "principal": 1,
            "annual_rate": 0.05,
            "years": 1,
            "currency": "chf",
        },
    ],
)
def test_invalid_requests_are_rejected(payload: dict) -> None:
    with pytest.raises(ValidationError):
        CalculateInput.model_validate(payload)


@pytest.mark.parametrize(
    "payload",
    [
        {
            "operation": "compound_interest",
            "principal": 12_345.67,
            "annual_rate": 0.031,
            "years": 17.5,
            "compounding_per_year": 4,
        },
        {
            "operation": "future_value",
            "present_value": 5_000,
            "annual_rate": 0.04,
            "years": 30,
            "periodic_payment": 250,
            "payments_per_year": 12,
            "payment_timing": "begin",
        },
        {
            "operation": "present_value",
            "future_value": 1_000_000,
            "annual_rate": 0.07,
            "years": 40,
            "periodic_payment": 500,
            "payments_per_year": 12,
        },
        {
            "operation": "inflation_adjustment",
            "amount": 50_000,
            "yearly_rates": [0.009, 0.006, -0.007, 0.028, 0.021],
        },
        {"operation": "growth_rate", "start_value": 8_000_000, "end_value": 9_000_000, "years": 13},
        {"operation": "growth_rate", "start_value": 10, "end_value": 0, "years": 3},
    ],
)
def test_verify_agrees_with_calculation(payload: dict) -> None:
    req = CalculateInput.model_validate(payload)
    check = verify(VerifyInput(request=req.root, computed=calculate(req)))
    assert check.consistent, check


def test_verify_detects_a_wrong_result() -> None:
    req = CalculateInput.model_validate(
        {"operation": "compound_interest", "principal": 10_000, "annual_rate": 0.05, "years": 20}
    )
    wrong = calculate(req).model_copy(update={"result": 26_000.0})
    check = verify(VerifyInput(request=req.root, computed=wrong))
    assert not check.consistent and check.abs_difference == pytest.approx(532.98, abs=0.01)


async def test_registered_in_default_registry() -> None:
    reg = default_registry()
    call = await reg.call(
        "finance.calculate",
        {
            "operation": "present_value",
            "future_value": 10_000,
            "annual_rate": 0.05,
            "years": 10,
        },
    )
    assert call.output["result"] == 6_139.13
    assert reg.get("finance.verify").kind.value == "validated"
    with pytest.raises(InputValidationError):
        await reg.call("finance.calculate", {"operation": "present_value"})


def test_display_is_formatted_deterministically() -> None:
    money = calc(operation="compound_interest", principal=10_000, annual_rate=0.05, years=20)
    rate = calc(operation="growth_rate", start_value=8.0, end_value=9.0, years=13)
    assert money.display == "CHF 26'532.98"
    assert rate.display == "0.91 %"


def test_future_value_starts_from_zero_by_default() -> None:
    r = calc(
        operation="future_value",
        annual_rate=0.04,
        years=10,
        periodic_payment=200,
        payments_per_year=12,
    )
    assert r.result == 29_449.96


def test_payment_for_a_savings_goal_and_a_loan() -> None:
    from peritus.tools.finance import CalculateInput, VerifyInput, calculate, verify

    cases = [
        ({"target_amount": 50000, "present_value": 5000, "annual_rate": 0.02, "years": 5}, 705.42),
        (
            {"purpose": "loan_repayment", "present_value": 30000, "annual_rate": 0.05, "years": 4},
            690.88,
        ),
        ({"target_amount": 1200, "annual_rate": 0, "years": 1}, 100.0),
        ({"target_amount": 100, "present_value": 200, "annual_rate": 0.01, "years": 1}, 0.0),
    ]
    for fields, expected in cases:
        req = CalculateInput.model_validate({"operation": "payment", **fields})
        res = calculate(req)
        assert res.result == expected
        assert verify(VerifyInput(request=req.root, computed=res)).consistent


def test_payment_needs_a_goal_or_a_principal() -> None:
    import pytest
    from pydantic import ValidationError

    from peritus.tools.finance import CalculateInput

    with pytest.raises(ValidationError):
        CalculateInput.model_validate({"operation": "payment", "annual_rate": 0.01, "years": 2})
    with pytest.raises(ValidationError):
        CalculateInput.model_validate(
            {"operation": "payment", "purpose": "loan_repayment", "annual_rate": 0.01, "years": 2}
        )
