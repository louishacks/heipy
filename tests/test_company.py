"""Accounting lot 4: shareholder loan interest (ESTV 2026), Swiss GAAP FER size, payroll
reconciliation. Expected values worked out by hand in the comments."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.errors import ToolError
from peritus.tools import company, default_registry

ROOT = Path(__file__).resolve().parents[1]


def loan(**fields: object) -> company.LoanResult:
    req = company.LoanRequest.model_validate({"year": 2026, **fields})
    result = company.loan_interest(req)
    assert company.verify_loan_interest(
        company.LoanVerifyInput(request=req, computed=result)
    ).consistent
    return result


def test_loan_to_shareholder_below_the_minimum() -> None:
    # 3/4 % x 200,000 = 1,500; charged 0.25 % = 500 -> 1,000, withholding tax 350
    r = loan(loan="to_shareholder", amount=200000, rate_charged=0.0025)
    assert (r.interest, r.hidden_distribution, r.withholding_tax) == (1500, 1000, 350)
    assert r.limit == "minimum"


def test_loan_financed_by_debt_in_two_tiers() -> None:
    # 10 m x (1 % + 1/2 %) + 2 m x (1 % + 1/4 %) = 150,000 + 25,000
    r = loan(loan="to_shareholder", amount=12_000_000, financed_by_debt=True, own_cost=0.01)
    assert r.interest == 175000
    # cheap debt: 0.1 % + 1/2 % = 0.6 % < 3/4 % -> 3/4 % of 100,000 = 750
    r = loan(loan="to_shareholder", amount=100000, financed_by_debt=True, own_cost=0.001)
    assert r.interest == 750


def test_real_estate_loan_above_two_thirds() -> None:
    # 600,000 x 1.25 % + 200,000 x 2 % = 7,500 + 4,000; charged 2 % = 16,000 -> 4,500
    r = loan(loan="real_estate_housing", amount=800000, market_value=900000, rate_charged=0.02)
    assert (r.interest, r.hidden_distribution, r.limit) == (11500, 4500, "maximum")
    # industry, all under 2/3: 300,000 x 1.75 % = 5,250
    assert loan(loan="real_estate_industry", amount=300000, market_value=900000).interest == 5250


def test_operating_loans_and_months() -> None:
    # 1 m x 3.5 % + 0.5 m x 1.5 % = 42,500
    assert loan(loan="operating_trading", amount=1_500_000).interest == 42500
    # 600,000 x 3 % x 6/12 = 9,000
    assert loan(loan="operating_holding", amount=600000, months=6).interest == 9000
    # charged within the maximum: no hidden distribution
    assert loan(loan="operating_holding", amount=600000, rate_charged=0.02).hidden_distribution == 0


def test_loan_needs_its_inputs_and_a_pinned_year() -> None:
    with pytest.raises(ValueError, match="market value"):
        company.LoanRequest(year=2026, loan="real_estate_housing", amount=1)
    with pytest.raises(ValueError, match="own cost"):
        company.LoanRequest(year=2026, loan="to_shareholder", amount=1, financed_by_debt=True)
    with pytest.raises(ToolError, match="2026"):
        company.loan_interest(company.LoanRequest(year=2025, loan="to_shareholder", amount=1))


# --------------------------------------------------------------------------- FER size


def fer(
    prev: tuple[float, float, float], last: tuple[float, float, float], **kw: object
) -> company.FerResult:
    def year(t: tuple[float, float, float]) -> dict[str, float]:
        return {"balance_sheet_total": t[0], "revenue": t[1], "full_time_jobs": t[2]}

    req = company.FerRequest.model_validate(
        {"previous_year": year(prev), "last_year": year(last), **kw}
    )
    result = company.fer_size(req)
    assert company.verify_fer_size(company.FerVerifyInput(request=req, computed=result)).consistent
    return result


def test_fer_size_two_of_three() -> None:
    # only total assets above 10 m: one criterion -> core FER
    assert fer((12e6, 15e6, 40), (12e6, 15e6, 40)).core_fer_allowed
    # fer.ch: two criteria must stay below the limits in both years; two exceeded in the
    # last year alone is enough to lose the core FER
    assert not fer((8e6, 15e6, 40), (12e6, 25e6, 40)).core_fer_allowed
    # two criteria in both years
    r = fer((12e6, 25e6, 40), (12e6, 25e6, 40))
    assert not r.core_fer_allowed and r.criteria_exceeded_last == 2
    # exactly at the limits is not above them
    assert fer((10e6, 20e6, 50), (10e6, 20e6, 50)).criteria_exceeded_last == 0


def test_fer_listed_and_group() -> None:
    r = fer((1e6, 1e6, 5), (1e6, 1e6, 5), listed=True, group=True)
    assert not r.core_fer_allowed and "FER 30" in r.standards and "FER 31" in r.standards


# --------------------------------------------------------------------------- payroll


def test_payroll_reconciliation() -> None:
    # 500,000 x 10.6 % + 450,000 x 2.2 % = 53,000 + 9,900 = 62,900; booked 63,000 -> 100
    req = company.PayrollReconciliationRequest(year=2026, booked_wages=520000, ahv_wages=500000,
                                               alv_wages=450000, booked_contributions=63000)  # fmt: skip
    r = company.payroll_reconciliation(req)
    assert (r.wage_difference, r.expected_contributions, r.contribution_difference) == (
        20000, 62900, 100,
    )  # fmt: skip
    assert r.differences == 2
    assert company.verify_payroll_reconciliation(
        company.PayrollReconciliationVerifyInput(request=req, computed=r)
    ).consistent


async def test_skills_run_on_their_examples() -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    for skill, name, value in (
        ("swiss-shareholder-loan-interest", "current-account.json", 1000),
        ("swiss-gaap-fer-size", "medium.json", 1),
        ("swiss-payroll-reconciliation", "year.json", 20000),
    ):
        example = ROOT / "skills" / skill / "examples" / name
        result = await rt.run_skill(skill, json.loads(example.read_text()))
        assert result.status == "success", result.error
        assert result.data and result.data["result"] == value


def test_schemas_match_the_models() -> None:
    for skill, inp, out in (
        ("swiss-shareholder-loan-interest", company.LoanRequest, company.LoanResult),
        ("swiss-gaap-fer-size", company.FerRequest, company.FerResult),
        ("swiss-payroll-reconciliation", company.PayrollReconciliationRequest,
         company.PayrollReconciliationResult),
    ):  # fmt: skip
        folder = ROOT / "skills" / skill / "schemas"
        assert json.loads((folder / "input.json").read_text()) == inp.model_json_schema()
        assert json.loads((folder / "output.json").read_text()) == out.model_json_schema()
