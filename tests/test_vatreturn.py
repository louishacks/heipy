"""Accounting lot 3: VAT return (effective method) and VAT reconciliation. Expected
values worked out by hand in the comments; rates since 2024: 8.1 %, 2.6 %, 3.8 %."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from heipy import Runtime, SkillRegistry
from heipy.errors import ToolError
from heipy.tools import default_registry, vatreturn

ROOT = Path(__file__).resolve().parents[1]


def vat_return(**fields: object) -> vatreturn.VatReturnResult:
    req = vatreturn.VatReturnRequest.model_validate(fields)
    result = vatreturn.vat_return(req)
    assert vatreturn.verify_vat_return(
        vatreturn.VatReturnVerifyInput(request=req, computed=result)
    ).consistent
    return result


QUARTER = {"period_start": "2026-01-01", "period_end": "2026-03-31"}


def test_quarter_by_figures() -> None:
    # 289 = 80,000 + 20,000; 299 = 400,000; 303: 28,350; 313: 1,300; 399 = 29,650;
    # 479 = 12,000 + 3,000 - 500 = 14,500; 500 = 15,150; due 31.3 + 60 days = 30.5.2026
    r = vat_return(**QUARTER, turnover=500000, exempt=80000, reductions=20000, normal=350000,
                   reduced=50000, input_materials=12000, input_investments=3000,
                   input_corrections=500)  # fmt: skip
    assert (r.deductions, r.taxable, r.tax_due, r.input_tax) == (100000, 400000, 29650, 14500)
    assert (r.payable, r.credit, r.result, r.split_difference) == (15150, 0, 15150, 0)
    assert r.due_date == dt.date(2026, 5, 30)
    figures = {line.figure: line.amount for line in r.lines}
    assert figures["303"] == 28350 and figures["313"] == 1300 and figures["500"] == 15150
    # Each figure filled in on the form is listed, in the form's order.
    assert [line.figure for line in r.lines] == [
        "200", "220", "235", "289", "299", "303", "313", "399", "400", "405", "415", "479", "500"
    ]  # fmt: skip
    assert (figures["220"], figures["235"], figures["415"]) == (80000, 20000, 500)


def test_amounts_with_vat_and_a_credit() -> None:
    # 108,100 x 8.1 / 108.1 = 8,100; input tax 9,000 -> credit 900 (figure 510)
    r = vat_return(**QUARTER, amounts_include_vat=True, turnover=108100, normal=108100,
                   input_materials=9000)  # fmt: skip
    assert (r.tax_due, r.credit, r.result) == (8100, 900, -900)
    assert r.lines[-1].figure == "510"


def test_acquisition_tax_and_reductions() -> None:
    # 8.1 % x 10,000 = 810 tax and 810 acquisition tax on 10,000 of foreign services;
    # 479 = 810 - 100 (subsidies, 420) = 710; 500 = 1,620 - 710 = 910
    r = vat_return(**QUARTER, turnover=10000, normal=10000, acquisitions=10000,
                   input_materials=810, input_reductions=100)  # fmt: skip
    assert (r.tax_due, r.input_tax, r.result) == (1620, 710, 910)


def test_split_difference_is_reported() -> None:
    # 299 = 100,000 but only 90,000 split by rate
    r = vat_return(**QUARTER, turnover=100000, normal=90000)
    assert r.split_difference == 10000
    assert any("differs from the turnover split by rate" in n for n in r.assumptions)


def test_refusals() -> None:
    with pytest.raises(ToolError, match="rate change"):
        vatreturn.vat_return(vatreturn.VatReturnRequest(
            period_start="2023-07-01", period_end="2024-06-30", turnover=1, normal=1))  # fmt: skip
    with pytest.raises(ToolError, match="by rate"):
        vatreturn.vat_return(vatreturn.VatReturnRequest(**QUARTER, turnover=1000))
    with pytest.raises(ToolError, match="exceed"):
        vatreturn.vat_return(vatreturn.VatReturnRequest(**QUARTER, turnover=10, exempt=20))


def test_old_rates_in_2023() -> None:
    # 7.7 % x 100,000 = 7,700
    r = vat_return(period_start="2023-01-01", period_end="2023-03-31", turnover=100000,
                   normal=100000)  # fmt: skip
    assert r.tax_due == 7700


# --------------------------------------------------------------------------- reconciliation


def reconcile(**fields: object) -> vatreturn.ReconciliationResult:
    req = vatreturn.ReconciliationRequest.model_validate(fields)
    result = vatreturn.vat_reconciliation(req)
    assert vatreturn.verify_vat_reconciliation(
        vatreturn.ReconciliationVerifyInput(request=req, computed=result)
    ).consistent
    return result


def test_reconciliation_of_a_year() -> None:
    # turnover 1,000,000 - 995,000 = 5,000; output tax 81,000 - 80,595 = 405; input tax 0
    r = reconcile(year_end="2026-12-31", booked_turnover=1000000,
                  declared_turnover=[240000, 260000, 250000, 245000], booked_output_tax=81000,
                  declared_tax=[19440, 21060, 20250, 19845], booked_input_tax=30000,
                  declared_input_tax=[7000, 8000, 7500, 7500])  # fmt: skip
    assert [c.difference for c in r.comparisons] == [5000, 405, 0]
    assert (r.differences, r.result) == (2, 5000)
    # 31 + 28 + 31 + 30 + 31 + 29 = 180 days
    assert r.correction_deadline == dt.date(2027, 6, 29)


def test_tolerance_and_negative_difference() -> None:
    r = reconcile(year_end="2026-12-31", booked_output_tax=100, declared_tax=[100.4], tolerance=1)
    assert r.comparisons[0].difference == -0.4 and r.differences == 0


def test_reconciliation_needs_a_pair() -> None:
    with pytest.raises(ValueError):
        vatreturn.ReconciliationRequest(year_end="2026-12-31", booked_turnover=1)


async def test_skills_run_on_their_examples() -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    for skill, name, value in (
        ("swiss-vat-return", "quarter.json", 15150),
        ("swiss-vat-reconciliation", "year.json", 5000),
    ):
        example = ROOT / "skills" / skill / "examples" / name
        result = await rt.run_skill(skill, json.loads(example.read_text()))
        assert result.status == "success", result.error
        assert result.data and result.data["result"] == value


def test_schemas_match_the_models() -> None:
    for skill, inp, out in (
        ("swiss-vat-return", vatreturn.VatReturnRequest, vatreturn.VatReturnResult),
        ("swiss-vat-reconciliation", vatreturn.ReconciliationRequest,
         vatreturn.ReconciliationResult),
    ):  # fmt: skip
        folder = ROOT / "skills" / skill / "schemas"
        assert json.loads((folder / "input.json").read_text()) == inp.model_json_schema()
        assert json.loads((folder / "output.json").read_text()) == out.model_json_schema()


def test_form_figures_are_names_not_values() -> None:
    from heipy.routing import unused_numbers

    assert unused_numbers({"turnover": 500000}, "chiffre 200 = 500 000") == []
    assert unused_numbers({"input_tax": 4000}, "Ziffer 400: 4'000") == []
    assert unused_numbers({"turnover": 1}, "figure 200 is 1, and 300 more") == [300]
