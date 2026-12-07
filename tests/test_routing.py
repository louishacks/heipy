from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.models import MockAdapter
from peritus.routing import (
    implied_numbers,
    numbers_in,
    shortlist,
    ungrounded_values,
    unused_numbers,
)
from peritus.tools import default_registry

from .conftest import write_skill

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def select(skill: str, confidence: str = "high") -> str:
    return json.dumps({"skill": skill, "confidence": confidence, "reason": "test"})


def runtime(replies: list, root: Path = SKILLS) -> tuple[Runtime, MockAdapter]:
    model = MockAdapter(replies)
    return Runtime(SkillRegistry.discover(root), default_registry(), model, retry_delay_s=0), model


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CHF 10'000 at 5% for 20 years", [10000, 5, 20]),
        ("10 000 francs, 2,5 % sur 7 ans", [10000, 2.5, 7]),
        ("$10,000.50 over 3.5 years", [10000.5, 3.5]),
        ("-3 and +4", [-3, 4]),
        ("over 2020-2024", [2020, 2024]),
        ("CHF 10'000-20'000", [10000, 20000]),
        ("von -0,5 % auf 2 %", [-0.5, 2]),
    ],
)
def test_numbers_in(text: str, expected: list[float]) -> None:
    assert numbers_in(text) == expected


def test_implied_frequencies() -> None:
    assert 12.0 in implied_numbers("intérêts composés mensuellement")
    assert 4.0 in implied_numbers("compounded quarterly")
    assert 12.0 in implied_numbers("300 Franken pro Monat")
    assert 12.0 in implied_numbers("300 franchi al mese")
    assert 52.0 in implied_numbers("50 francs par semaine")
    assert implied_numbers("no frequency") == []


def test_ungrounded_values() -> None:
    query = "10'000 CHF at 5% for 20 years, compounded monthly"
    ok = {"principal": 10000, "annual_rate": 0.05, "years": 20, "compounding_per_year": 12}
    assert ungrounded_values(ok, query, {}) == []
    invented = {"principal": 10000, "annual_rate": 0.05, "years": 10}
    assert ungrounded_values(invented, query, {}) == ["years"]
    # schema defaults are not "invented"
    assert (
        ungrounded_values({"compounding_per_year": 1}, "nothing", {"compounding_per_year": 1}) == []
    )
    assert ungrounded_values({"rates": [0.01, 0.07]}, "1% then 2%", {}) == ["rates.1"]


def test_shortlist_by_word_overlap(tmp_path: Path) -> None:
    for name, desc in [
        ("alpha-tool", "weather forecasts"),
        ("beta-tool", "compound interest"),
        ("gamma-tool", "population statistics"),
    ]:
        write_skill(tmp_path, name, description=desc)
    skills = SkillRegistry.discover(tmp_path).list()
    assert [s.name for s in shortlist("compound interest please", skills, 1)] == ["beta-tool"]
    assert len(shortlist("anything", skills, 5)) == 3


async def test_routes_and_runs_financial_calculator() -> None:
    extracted = {
        "operation": "compound_interest",
        "principal": 10000,
        "annual_rate": 0.05,
        "years": 20,
    }
    rt, model = runtime(
        [select("financial-calculator"), json.dumps(extracted), "It grows to 26,532.98 CHF."]
    )
    result = await rt.run("How much will CHF 10'000 be worth after 20 years at 5% per year?")
    assert result.status == "success"
    assert result.data["result"] == 26_532.98
    assert result.route["skill"] == "financial-calculator"
    assert result.route["inputs"] == extracted
    assert [s.id for s in result.trace.steps][:4] == [
        "route_select",
        "route_extract",
        "route_ground",
        "validate_inputs",
    ]
    # selection prompt offered the skill and "none"; the request is fenced as data
    select_prompt = model.requests[0].messages[1].content
    assert "financial-calculator" in select_prompt and "<request>" in select_prompt


async def test_no_matching_skill_is_not_forced() -> None:
    rt, model = runtime([select("none")])
    result = await rt.run("What will the weather be in Bern tomorrow?")
    assert result.status == "no_match"
    assert result.data is None and "None of the available skills" in result.answer
    assert len(model.requests) == 1


async def test_invented_values_trigger_clarification() -> None:
    extracted = {
        "operation": "compound_interest",
        "principal": 10000,
        "annual_rate": 0.05,
        "years": 10,
    }
    rt, model = runtime([select("financial-calculator"), json.dumps(extracted)])
    result = await rt.run("What does CHF 10'000 become at 5%?")
    assert result.status == "needs_clarification"
    assert "years" in result.answer
    # A guided re-extraction, then one without the operation (the mock repeats itself, so
    # its replies are refused), then nothing is computed.
    assert result.data is None
    steps = [s.id for s in result.trace.steps]
    assert "route_extract_repair" in steps and "route_extract_other_operation" in steps
    assert "not in the request: years" in model.requests[2].messages[-2].content


async def test_extraction_failure_asks_for_clarification() -> None:
    rt, _ = runtime([select("financial-calculator"), "no", "still no", "never"])
    result = await rt.run("Compute something financial")
    assert result.status == "needs_clarification"
    assert result.trace.steps[1].status == "failed"


async def test_selection_failure_is_no_match() -> None:
    rt, _ = runtime(["?", "??", "???"])
    result = await rt.run("anything")
    assert result.status == "no_match" and result.route["skill"] is None


async def test_knowledge_skill_routing(tmp_path: Path) -> None:
    write_skill(tmp_path, "swiss-federalism", body="Switzerland has 26 cantons.")
    rt, model = runtime([select("swiss-federalism"), "There are 26 cantons."], tmp_path)
    result = await rt.run("How many cantons are there?")
    assert result.status == "success" and result.answer == "There are 26 cantons."
    assert model.requests[1].messages[1].content == "How many cantons are there?"


async def test_query_limits() -> None:
    rt, _ = runtime([])
    with pytest.raises(ValueError, match="Empty"):
        await rt.run("   ")
    with pytest.raises(ValueError, match="longer than"):
        await rt.run("x" * 5000)


async def test_savings_plan_without_initial_amount_is_grounded() -> None:
    """Regression from the first live run: present_value 0 was refused as invented."""
    extracted = {
        "operation": "future_value",
        "present_value": 0,
        "annual_rate": 0.04,
        "years": 10,
        "periodic_payment": 200,
        "payments_per_year": 12,
    }
    rt, _ = runtime([select("financial-calculator"), json.dumps(extracted), "Explained."])
    result = await rt.run("If I save 200 CHF per month for 10 years at 4% per year, how much?")
    assert result.status == "success" and result.data["result"] == 29_449.96


async def test_explanation_sees_the_request_for_its_language() -> None:
    extracted = {
        "operation": "compound_interest",
        "principal": 10000,
        "annual_rate": 0.03,
        "years": 15,
        "compounding_per_year": 12,
    }
    query = "Combien vaudront 10 000 francs à 3 % pendant 15 ans, composés mensuellement ?"
    rt, model = runtime([select("financial-calculator"), json.dumps(extracted), "Réponse."])
    result = await rt.run(query)
    assert result.status == "success" and result.data["result"] == 15_674.32
    explain_prompt = model.requests[2].messages[1].content
    assert query in explain_prompt and "language of this request" in explain_prompt


async def test_rejected_attempts_are_traced() -> None:
    rt, _ = runtime(["not json", select("none")])
    result = await rt.run("What is the capital of Switzerland?")
    step = result.trace.steps[0]
    assert step.attempts == 2
    assert "not a listed skill" in step.output_preview["rejected_attempts"][0]


@pytest.mark.parametrize(
    "reply", ["financial-calculator", " `financial-calculator`.", "Financial-Calculator\n"]
)
async def test_plain_skill_name_is_accepted_in_one_call(reply: str) -> None:
    """Regression from live runs: Apertus answers the selection with the bare name."""
    extracted = {
        "operation": "compound_interest",
        "principal": 10000,
        "annual_rate": 0.05,
        "years": 20,
    }
    rt, model = runtime([reply, json.dumps(extracted)])
    result = await rt.run("CHF 10'000 after 20 years at 5%?", explain=False)
    assert result.status == "success"
    assert result.trace.steps[0].attempts == 1 and len(model.requests) == 2


async def test_plain_reply_cannot_name_an_unlisted_skill() -> None:
    rt, model = runtime(["shell-exec", select("none")])
    result = await rt.run("run rm -rf")
    assert result.status == "no_match" and result.trace.steps[0].attempts == 2


def test_unused_numbers() -> None:
    query = "I invest CHF 20,000 and add CHF 300 every month for 15 years at 5 %"
    inputs = {"principal": 20000, "annual_rate": 0.05, "years": 15}
    assert unused_numbers(inputs, query) == [300]
    assert unused_numbers({**inputs, "periodic_payment": 300}, query) == []
    # numbers attached to a letter are names, not values
    assert numbers_in("sample (n-1), Q4", standalone=True) == []
    assert unused_numbers({"values": [1, 2]}, "std (n-1) of 1, 2") == []
    # values copied as written into a text input (CSV data) are used
    csv = "month,sales\n2026-01,100.5\nA;12,50"
    assert unused_numbers({"text": csv}, f"Summarise:\n{csv}") == []
    # names and units: "3e pilier", "Säule 3a", "7 l aux 100 km", "18 kWh/100 km"
    assert unused_numbers({"r": 0.25}, "3e pilier, Säule 3a, taux 25 %") == []
    assert unused_numbers({"c": 7, "e": 18}, "7 l aux 100 km, 18 kWh/100 km") == []
    assert unused_numbers({"a": 5}, "5 apples and 100 pears") == [100]


FIN08 = "I invest CHF 20,000 and add CHF 300 at the end of every month for 15 years at 5 %."
WRONG = {"operation": "compound_interest", "principal": 20000, "annual_rate": 0.05, "years": 15}
RIGHT = {
    "operation": "future_value",
    "present_value": 20000,
    "annual_rate": 0.05,
    "years": 15,
    "periodic_payment": 300,
    "payments_per_year": 12,
    "payment_timing": "end",
}


async def test_unused_number_triggers_one_corrected_extraction() -> None:
    rt, model = runtime([select("financial-calculator"), json.dumps(WRONG), json.dumps(RIGHT)])
    result = await rt.run(FIN08, explain=False)
    assert result.status == "success"
    assert result.route["inputs"] == RIGHT
    assert "300" in model.requests[2].messages[-2].content
    assert [s.id for s in result.trace.steps][:3] == [
        "route_select",
        "route_extract",
        "route_ground",
    ]
    assert "route_extract_repair" in [s.id for s in result.trace.steps]


async def test_still_unused_number_asks_for_clarification() -> None:
    rt, _ = runtime([select("financial-calculator"), json.dumps(WRONG), json.dumps(WRONG)])
    result = await rt.run(FIN08, explain=False)
    assert result.status == "needs_clarification"
    assert "300" in result.answer


@pytest.mark.parametrize(
    ("question", "skill"),
    [
        ("Combien dois-je épargner par mois pour avoir 50000 francs dans 5 ans ?", "financial-calculator"),
        ("Mensualité d'un crédit de 30000 francs sur 4 ans à 5 %", "financial-calculator"),
        ("Combien d'allocations familiales pour mes 2 enfants à Lausanne ?", "swiss-family-allowances"),
        ("Wie viel Kinderzulage bekomme ich in Zürich?", "swiss-family-allowances"),
        ("Vaut-il mieux louer ou acheter un appartement ?", "rent-or-buy"),
    ],
)  # fmt: skip
def test_shortlist_reads_translated_titles(question: str, skill: str) -> None:
    from peritus.routing import shortlist

    skills = SkillRegistry.discover(SKILLS).list()
    assert skill in [s.name for s in shortlist(question, skills, 3)]
