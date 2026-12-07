"""Units declared by tools: a ratio is shown and accepted only as a percentage.

Live cases (run D/E, 2026-12-07): Apertus wrote "l'inflation a été de 0.0284 %" for a
yearly change of 0.0284 and "GDP grew by 0.0151". Both figures were in the data, so the
number check accepted them; only the unit was wrong.
"""

from __future__ import annotations

from pathlib import Path

from peritus import Runtime, SkillRegistry
from peritus.facts import facts, render
from peritus.grounding import unsupported_numbers
from peritus.models import MockAdapter
from peritus.tools import default_registry, finance, stats, vat
from peritus.units import units_of

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def test_units_of_tool_models() -> None:
    assert units_of(stats.AnnualAggregate.model_json_schema()) == {
        "average_change": "ratio",
        "latest_change": "ratio",
        "change": "ratio",
    }
    assert units_of(vat.VatResult.model_json_schema())["rates_used"] == "ratio"
    assert units_of(finance.CalculateInput.model_json_schema())["annual_rate"] == "ratio"
    assert units_of(finance.FinanceResult.model_json_schema())["cagr"] == "ratio"
    assert units_of(None) == {}


def test_conflicting_units_are_dropped() -> None:
    schema = {
        "properties": {"x": {"type": "number", "unit": "ratio"}},
        "$defs": {"A": {"properties": {"x": {"type": "number", "unit": "chf"}}}},
    }
    assert units_of(schema) == {}


def test_ratio_facts_are_percentages_only() -> None:
    data = {
        "annual": {
            "latest_change": 0.0284,
            "years": [{"year": 2024, "value": 107.1, "change": 0.0151}],
        }
    }
    found = facts(data, {"annual": units_of(stats.AnnualAggregate.model_json_schema())})
    assert found["annual.latest_change"].text == "2.84 %"
    assert found["annual.latest_change"].unit == "ratio"
    assert "annual.latest_change_pct" not in found
    assert found["annual.years.0.change"].text == "1.51 %"
    assert found["annual.years.0.value"].text == "107.10"
    # The model may still add a sign of its own: never "2.84 % %".
    assert render("Inflation: {annual.latest_change} %.", found)[0] == "Inflation: 2.84 %."


def test_ratio_maps_and_self_described_results() -> None:
    found = facts(
        {
            "calculate": {"rates_used": {"normal": 0.081, "reduced": 0.026}},
            "growth": {"result": 0.0151, "unit": "ratio", "details": {"start_value": 100.0}},
        },
        {"calculate": units_of(vat.VatResult.model_json_schema())},
    )
    assert found["calculate.rates_used.normal"].text == "8.1 %"
    assert found["calculate.rates_used.reduced"].text == "2.6 %"
    assert found["growth.result"].text == "1.51 %"
    assert found["growth.details.start_value"].unit is None


def test_lists_of_ratios_have_no_total() -> None:
    found = facts({"s": {"rates": [0.01, 0.02]}}, {"s": {"rates": "ratio"}})
    assert found["s.rates.0"].text == "1 %"
    assert "s.rates.total" not in found


def test_grounding_refuses_a_ratio_with_the_wrong_unit() -> None:
    data = {"annual": {"latest_change": 0.0284, "average_change": 0.0151, "latest_year": 2024}}
    ratios = [0.0284, 0.0151]
    assert unsupported_numbers("L'inflation a été de 0.0284 %.", data, ratios=ratios) == [
        "0.0284 %"
    ]
    assert unsupported_numbers("GDP grew by 0.0151 in 2024.", data, ratios=ratios) == ["0.0151"]
    assert unsupported_numbers("Inflation: 2.84 %, on average 1.5 %.", data, ratios=ratios) == []
    # Without declared units the old behaviour stays.
    assert unsupported_numbers("GDP grew by 0.0151.", data) == []


def test_grounding_keeps_a_plain_value_equal_to_a_ratio() -> None:
    data = {"x": {"change": 0.25, "share_of_cost": 0.25}}
    assert unsupported_numbers("0.25", data, ratios=[0.25]) == []  # another datum has it
    assert unsupported_numbers("rate 0.05", {"r": 0.05}, "rate 0.05", ratios=[0.05]) == []


async def test_workflow_rewrites_a_ratio_written_as_a_decimal() -> None:
    model = MockAdapter(
        ["The value grew by 0.0151 a year.", "It grew by {calculate.result} a year."]
    )
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), model, retry_delay_s=0)
    result = await rt.run_skill(
        "financial-calculator",
        {"operation": "growth_rate", "start_value": 100, "end_value": 103.0428, "years": 2},
    )
    prompt = model.requests[0].messages[1].content
    assert "{calculate.result} = 1.51 %" in prompt
    assert result.answer == "It grew by 1.51 % a year."
    step = next(s for s in result.trace.steps if s.id == "explain")
    assert step.rejected[0]["unsupported"] == ["0.0151"]
