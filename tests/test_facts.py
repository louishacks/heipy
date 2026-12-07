"""Facts and placeholder answers, including the two arithmetic errors Apertus made live."""

from __future__ import annotations

from pathlib import Path

from peritus import Runtime, SkillRegistry
from peritus.facts import facts, format_number, listing, render
from peritus.models import MockAdapter
from peritus.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"
PAY_02 = {"gross_salary": 95000, "period": "year", "salaries_per_year": 12, "age": 47, "year": 2026}
PAY_03 = {"gross_salary": 40000, "period": "year", "salaries_per_year": 12, "year": 2026}


def runtime(model: MockAdapter) -> Runtime:
    return Runtime(SkillRegistry.discover(SKILLS), default_registry(), model, retry_delay_s=0)


def test_format_number() -> None:
    assert format_number("employer_cost_annual", 42560.0) == "42'560.00"
    assert format_number("year", 2026) == "2026"
    assert format_number("age", 47) == "47"
    assert format_number("count", 12345) == "12345"
    assert format_number("population", 9051029) == "9'051'029"
    assert format_number("correlation", 0.873214) == "0.8732"
    assert format_number("value", -0.725865) == "-0.7259"
    assert format_number("mean", 1234.5678) == "1'234.57"
    assert format_number("amount", 64.2) == "64.20"


def test_facts_with_totals_and_percent_forms() -> None:
    found = facts(
        {
            "inputs": {"year": 2026, "rate": 0.081, "flag": True},
            "calc": {
                "lines": [
                    {"item": "AHV/IV/EO", "base": 95000, "rate": 0.053, "annual": 5035.0},
                    {"item": "ALV", "base": 95000, "rate": 0.011, "annual": 1045.0},
                ],
                "values": [1, 2, 3.5],
            },
        }
    )
    assert found["inputs.year"].text == "2026"
    assert found["inputs.rate_pct"].text == "8.1"
    assert "inputs.flag" not in found
    assert found["calc.lines.ahv_iv_eo.annual"].text == "5'035.00"
    assert found["calc.lines.total.annual"].text == "6'080.00"
    assert "calc.lines.total.base" not in found and "calc.lines.total.rate" not in found
    assert found["calc.values.total"].value == 6.5
    assert "{calc.lines.total.annual} = 6'080.00 (sum of annual)" in listing(found)


def test_render() -> None:
    found = facts({"calc": {"cost": 42560.0}})
    text, unknown = render("Coût : CHF {calc.cost}, {calc.nope}.", found)
    assert text == "Coût : CHF 42'560.00, {calc.nope}." and unknown == ["calc.nope"]


async def test_live_error_pay_02_the_sum_now_exists() -> None:
    # Live, Apertus summed 5'035.00 + 1'045.00 + 4'819.50 as 10'589.50 (twice): dropped.
    wrong = "The employer cost is CHF 10,589.50."
    right = "Employer contributions total CHF {calculate.employer_contributions.total.annual}."
    model = MockAdapter([wrong, right])
    result = await runtime(model).run_skill("swiss-payroll", PAY_02)
    assert result.answer == "Employer contributions total CHF 10'899.50."
    prompt = model.requests[0].messages[1].content
    assert "{calculate.employer_contributions.total.annual} = 10'899.50" in prompt
    assert "do not type numbers yourself" in prompt
    step = next(s for s in result.trace.steps if s.id == "explain")
    assert step.rejected[0]["unsupported"] == ["CHF 10,589.50"]


async def test_live_error_pay_03_no_retyping() -> None:
    # Live, Apertus wrote the employer cost CHF 42'560.00 as CHF 4'256.00.
    model = MockAdapter(["Die Arbeitgeberkosten betragen CHF {calculate.employer_cost_annual}."])
    result = await runtime(model).run_skill("swiss-payroll", PAY_03)
    assert result.answer == "Die Arbeitgeberkosten betragen CHF 42'560.00."
    assert len(model.requests) == 1


async def test_unknown_placeholder_is_rewritten_then_dropped() -> None:
    model = MockAdapter(["Net: {calculate.net_salary}.", "Net: {calculate.netto}."])
    result = await runtime(model).run_skill("swiss-payroll", PAY_03)
    assert result.status == "partial" and result.answer is None
    retry = model.requests[1].messages[-1].content
    assert "{calculate.net_salary}" in retry and "placeholder" in retry


# Cases from the live run D/E (2026-12-07, 20261207T202124Z-b82efd / 20261207T202738Z-fe0a54)


def test_years_and_periods_are_not_grouped() -> None:
    found = facts({"change": {"start_period": 2014, "end_year": 2024, "start_value": 8237666.0}})
    assert found["change.start_period"].text == "2014"  # was rendered 2'014
    assert found["change.end_year"].text == "2024"


def test_numbers_in_braces_are_unwrapped_and_short_ids_resolved() -> None:
    found = facts(
        {
            "calculate": {"check_digits": 10, "date": "2026-06-01"},
            "rates": {"sources": [{"retrieved_at": "2026-12-07T10:00:00Z"}]},
        }
    )
    text, unknown = render(
        "{2024}: {9'051'029.00}, {check_digits}, {calculate.date}, {change.retrieved_at}, "
        "{retrieval_date}",
        found,
    )
    assert text == "2024: 9'051'029.00, 10, 2026-06-01, 2026-12-07, {retrieval_date}"
    assert unknown == ["retrieval_date"]


def test_percent_facts_leave_the_sign_to_the_text() -> None:
    found = facts({"rules": {"normal_rate": 0.081}})
    assert render("{rules.normal_rate_pct} %", found)[0] == "8.1 %"  # was "8.1 % %"
