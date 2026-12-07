"""Repairs of extracted inputs, from the misses of live runs D and E (2026-12-07)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.errors import SkillError
from peritus.models import MockAdapter
from peritus.repair import (
    LexiconEntry,
    accepts,
    apply_lexicon,
    identifiers,
    lexicon_matches,
    operations_listing,
    restore_identifiers,
)
from peritus.routing import format_spans, unused_numbers
from peritus.skills import load_skill
from peritus.tools import default_registry

from .conftest import write_skill

SKILLS = Path(__file__).resolve().parents[1] / "skills"
ACCOUNTING = {
    t["id"]: t
    for t in map(json.loads, (SKILLS.parent / "benchmarks" / "tasks-accounting.jsonl").open())
}
FINANCE = {
    t["id"]: t for t in map(json.loads, (SKILLS.parent / "benchmarks" / "tasks.jsonl").open())
}


def select(skill: str) -> str:
    return json.dumps({"skill": skill, "confidence": "high", "reason": "test"})


def runtime(replies: list) -> tuple[Runtime, MockAdapter]:
    model = MockAdapter(replies)
    registry = SkillRegistry.discover(SKILLS)
    return Runtime(registry, default_registry(), model, retry_delay_s=0), model


# --------------------------------------------------------------------------- identifiers


def test_identifiers_in_a_request() -> None:
    text = (
        "Pay to CH44 3199 9123 0008 8901 2, reference RF18 5390 0754 7034, "
        "QR reference 21 00000 00003 13947 14300 09017, amount CHF 1'250'000.00 on 2026-06-30."
    )
    assert identifiers(text) == [
        "CH4431999123000889012",
        "RF18539007547034",
        "210000000003139471430009017",
    ]
    assert identifiers("CHF 1'250'000.00, 12 345 francs, year 2026") == []


def test_mangled_reference_is_restored() -> None:
    # Live (qr-01): Apertus appended four digits to the 26 it was given.
    query = ACCOUNTING["qr-01"]["query"]
    inputs = {
        "operation": "create_reference",
        "kind": "qrr",
        "base": "000000000000000000000123459876",
    }
    fixed, changed, unknown = restore_identifiers(inputs, query)
    assert fixed["base"] == "00000000000000000000012345" and changed == ["base"]
    assert unknown == []
    # A correct copy, or a part of a longer identifier, is kept.
    same, changed, _ = restore_identifiers({"base": "00000000000000000000012345"}, query)
    assert changed == [] and same["base"] == "00000000000000000000012345"


def test_identifier_with_two_candidates_is_not_guessed() -> None:
    query = "References 11111111111111 and 22222222222222: which is valid?"
    _, changed, unknown = restore_identifiers({"reference": "33333333333333"}, query)
    assert changed == [] and unknown == ["reference"]


async def test_router_copies_the_reference() -> None:
    mangled = {
        "operation": "create_reference",
        "kind": "qrr",
        "base": "000000000000000000000123459876",
    }
    rt, model = runtime([select("swiss-qr-bill"), json.dumps(mangled)])
    result = await rt.run(ACCOUNTING["qr-01"]["query"], explain=False)
    assert result.status == "success" and result.data["check_digits"] == 7
    assert "00000000000000000000012345 (26 characters)" in model.requests[1].messages[1].content
    repair = next(s for s in result.trace.steps if s.id == "route_repair")
    assert repair.output_preview["changes"] == ["base: identifier copied from the request"]


# --------------------------------------------------------------------------- lexicon


def vat_lexicon() -> list[LexiconEntry]:
    return SkillRegistry.discover(SKILLS).get("swiss-vat").spec.lexicon


def test_lexicon_matches_terms_and_plurals_only() -> None:
    lex = vat_lexicon()
    assert lexicon_matches(lex, ACCOUNTING["vat-03"]["query"])["category"][0] == "reduced"
    assert lexicon_matches(lex, ACCOUNTING["vat-08"]["query"]) == {
        "nonprofit": (True, "sans but lucratif")
    }
    assert lexicon_matches(lex, "Frais de livraison et Buchhaltung") == {}
    # Terms for two values: left to the model.
    assert "category" not in lexicon_matches(lex, "Livres et repas au restaurant")


def test_lexicon_sets_a_field_only_where_the_operation_has_it() -> None:
    lex, schema = vat_lexicon(), SkillRegistry.discover(SKILLS).get("swiss-vat").input_schema
    query = ACCOUNTING["vat-03"]["query"]
    wrong = {"operation": "extract_vat", "amount": 64.2, "category": "normal", "date": "2026-09-01"}
    fixed, notes = apply_lexicon(lex, schema, wrong, query)
    assert fixed["category"] == "reduced" and notes == ["category: 'normal' -> 'reduced' ('livre')"]
    other = {"operation": "registration_check", "annual_turnover": 64.2}
    assert apply_lexicon(lex, schema, other, query) == (other, [])
    assert accepts(schema, {"operation": "registration_check"}, "nonprofit")
    assert not accepts(schema, {"operation": "nope"}, "category")


async def test_router_applies_the_reduced_rate_for_books() -> None:
    # Live (vat-03): Apertus extracted category "normal" for "uniquement des livres".
    wrong = {"operation": "extract_vat", "amount": 64.2, "category": "normal", "date": "2026-09-01"}
    rt, model = runtime([select("swiss-vat"), json.dumps(wrong)])
    result = await rt.run(ACCOUNTING["vat-03"]["query"], explain=False)
    assert result.status == "success"
    assert result.data["result"] == pytest.approx(
        ACCOUNTING["vat-03"]["expected"]["value"], abs=0.01
    )
    assert "'livre' -> category = \"reduced\"" in model.requests[1].messages[1].content


async def test_router_marks_a_nonprofit_association() -> None:
    # Live (vat-08): nonprofit false for a volunteer-run non-profit sports association.
    wrong = {
        "operation": "registration_check",
        "date": "2026",
        "annual_turnover": 180000,
        "nonprofit": False,
    }
    rt, _ = runtime([select("swiss-vat"), json.dumps(wrong)])
    result = await rt.run(ACCOUNTING["vat-08"]["query"], explain=False)
    assert result.status == "success" and result.data["result"] == 0


def test_lexicon_field_must_be_an_input(tmp_path: Path) -> None:
    spec = {
        "inputs": {"type": "object", "properties": {"x": {"type": "number"}}},
        "lexicon": [{"field": "category", "value": "reduced", "terms": ["livre"]}],
    }
    with pytest.raises(SkillError) as info:
        load_skill(write_skill(tmp_path, "lex-skill", spec=spec))
    assert "lexicon: field 'category' is not an input" in str(info.value.errors)


# --------------------------------------------------------------------------- format


def test_answer_format_clauses() -> None:
    query = ACCOUNTING["vat-08"]["query"]
    (start, end), *_ = format_spans(query)
    assert query[start:end].startswith("Réponds 1 pour oui, 0 pour non")
    assert format_spans("Round the result to 2 decimals.") == [(0, 30)]
    assert format_spans("Donne-moi la valeur de CHF 10'000 à 5 % sur 3 ans.") == []
    # Numbers of the clause are not values of the calculation.
    inputs = {"operation": "registration_check", "annual_turnover": 180000, "nonprofit": True}
    assert unused_numbers(inputs, "Turnover CHF 180,000. Answer 2 for yes, 3 for no.") == []
    assert unused_numbers(inputs, "Turnover CHF 180,000 and 3 shops.") == [3]


# --------------------------------------------------------------------------- guided repair


def test_operations_listing() -> None:
    schema = SkillRegistry.discover(SKILLS).get("financial-calculator").input_schema
    listing = operations_listing(schema)
    assert "- present_value(currency, future_value*, annual_rate*, years*," in listing
    assert "- future_value(" in listing and "periodic_payment" in listing


async def test_invented_zero_gets_a_guided_retry() -> None:
    # Live (fin-04): compound_interest with principal 0 instead of present_value.
    wrong = {"operation": "compound_interest", "principal": 0, "annual_rate": 0.035, "years": 15}
    right = {
        "operation": "present_value",
        "future_value": 100000,
        "annual_rate": 0.035,
        "years": 15,
    }
    rt, model = runtime([select("financial-calculator"), json.dumps(wrong), json.dumps(right)])
    result = await rt.run(FINANCE["fin-04"]["query"], explain=False)
    assert result.status == "success"
    assert result.data["result"] == pytest.approx(FINANCE["fin-04"]["expected"]["value"], abs=1)
    guidance = model.requests[2].messages[-2].content
    assert "not in the request: principal" in guidance and "not even 0" in guidance
    assert "- present_value(" in guidance


# --------------------------------------------------------------------------- run F misses

HOLDOUT = {
    t["id"]: t
    for t in map(
        json.loads, (SKILLS.parent / "benchmarks" / "tasks-holdout.jsonl").open(encoding="utf-8")
    )
}


def test_request_dates_and_fill() -> None:
    from peritus.repair import fill_date, request_dates, without_operation

    assert request_dates("Rechnung vom Februar 2026") == [dt.date(2026, 2, 28)]
    assert request_dates("In 2022 a hotel invoice") == [dt.date(2022, 12, 31)]
    assert request_dates("le 15 janvier 2026, CHF 1'250") == [dt.date(2026, 1, 15)]
    schema = SkillRegistry.discover(SKILLS).get("swiss-vat").input_schema
    inputs = {"operation": "extract_vat", "amount": 540, "category": "accommodation"}
    filled, notes = fill_date(schema, inputs, HOLDOUT["h-vat-03"]["query"])
    assert filled["date"] == "2022-12-31" and notes == ["date: 2022-12-31 read in the request"]
    # Two dates, or a date already given: left alone.
    assert fill_date(schema, inputs, "Between 2021 and March 2023")[1] == []
    given = {**inputs, "date": "2021-05-01"}
    assert fill_date(schema, given, HOLDOUT["h-vat-03"]["query"]) == (given, [])
    fin = SkillRegistry.discover(SKILLS).get("financial-calculator").input_schema
    narrowed = without_operation(fin, "compound_interest")
    assert "compound_interest" not in operations_listing(narrowed)
    assert "compound_interest" not in narrowed["discriminator"]["mapping"]
    assert without_operation(fin, "nope") is None


@pytest.mark.parametrize(
    ("task_id", "extracted"),
    [
        # Apertus's own inputs in run F (20261207T210519Z-670173), first extraction.
        ("h-vat-02", {"operation": "extract_vat", "amount": 412.5, "category": "normal"}),
        ("h-vat-03", {"operation": "extract_vat", "amount": 540, "category": "accommodation"}),
        (
            "h-vat-05",
            {"operation": "registration_check", "annual_turnover": 85000, "nonprofit": False},
        ),
        ("h-pay-02", {"gross_salary": 24000, "year": 2026, "salaries_per_year": 12}),
        ("h-calc-01", {"expression": "(1'250.40 + 389.75) × 3 − 412.15"}),
    ],
)
async def test_run_f_inputs_now_give_the_expected_value(task_id: str, extracted: dict) -> None:
    task = HOLDOUT[task_id]
    rt, _ = runtime([select(task["peritus"]["skill"]), json.dumps(extracted)])
    result = await rt.run(task["query"], explain=False)
    assert result.status == "success", result.answer
    value = result.data
    for key in task["peritus"]["path"]:
        value = value[key]
    assert value == pytest.approx(task["expected"]["value"], abs=task["expected"]["abs_tol"] + 1e-9)


async def test_same_wrong_operation_twice_then_another_operation() -> None:
    # Run F, h-fin-01: compound_interest with principal 0, repeated on the guided retry.
    wrong = {
        "operation": "compound_interest",
        "principal": 0,
        "annual_rate": 0.03,
        "years": 30,
        "compounding_per_year": 12,
    }
    right = {
        "operation": "future_value",
        "annual_rate": 0.03,
        "years": 30,
        "periodic_payment": 250,
        "payments_per_year": 12,
    }
    task = HOLDOUT["h-fin-01"]
    rt, model = runtime(
        [select("financial-calculator"), json.dumps(wrong), json.dumps(wrong), json.dumps(right)]
    )
    result = await rt.run(task["query"], explain=False)
    assert result.status == "success"
    assert result.data["result"] == pytest.approx(task["expected"]["value"], abs=1)
    last_schema = model.requests[3].messages[1].content
    assert (
        '"compound_interest"'
        not in last_schema.split("Input JSON Schema:")[1].split("<request>")[0]
    )


def test_german_compounds_match_long_nouns_only() -> None:
    lex = vat_lexicon()
    assert lexicon_matches(lex, "Zeitungsabo vom Februar")["category"][0] == "reduced"
    assert "category" not in lexicon_matches(lex, "Buchhaltung und Buchungen")
    assert lexicon_matches(lex, "eine Hotelübernachtung")["category"][0] == "accommodation"
    assert lexicon_matches(lex, "die Restaurantrechnung")["category"][0] == "normal"


THIRD = {
    t["id"]: t
    for t in map(
        json.loads, (SKILLS.parent / "benchmarks" / "tasks-third.jsonl").open(encoding="utf-8")
    )
}


@pytest.mark.parametrize(
    ("task_id", "expression"),
    [
        # Apertus's expressions in run G (20261207T212725Z-4a42c2).
        ("t-calc-01", "3450 ÷ 12 + 17,5 % de 800"),
        ("t-calc-02", "2,875.40 - 1,099.95 + 312.10"),
    ],
)
async def test_run_g_expressions_now_evaluate(task_id: str, expression: str) -> None:
    task = THIRD[task_id]
    rt, _ = runtime([select("exact-calculator"), json.dumps({"expression": expression})])
    result = await rt.run(task["query"], explain=False)
    assert result.status == "success", result.answer
    assert result.data["result"] == pytest.approx(task["expected"]["value"], abs=1e-9)


def test_calculator_notation_keeps_argument_commas() -> None:
    from peritus.tools.calc import CalcInput, evaluate

    def value(e: str) -> float:
        return evaluate(CalcInput(expression=e)).result

    assert value("max(1,2)") == 2 and value("round(2.555, 2)") == 2.56
    assert value("17.5 % of 800") == 140 and value("1,250 + 3") == 1253
