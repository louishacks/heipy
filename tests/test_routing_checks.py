"""Routing checks fixed after benchmark v2 (docs/benchmark-v2.md, "After the first run").

Three weaknesses of the first run: invented dates and cantons were not caught (missing data
was answered instead of asked about), the number check refused correct extractions
(Italian thousands, ordinals, implicit values), and some finance questions went to the
wrong skill. Every case here runs offline with scripted model replies.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from peritus import SkillRegistry, normalize
from peritus.models import MockAdapter
from peritus.routing import (
    Router,
    implied_numbers,
    offered,
    request_day_set,
    unused_numbers,
)

ROOT = Path(__file__).resolve().parents[1]
SKILLS = {s.name: s for s in SkillRegistry.discover(ROOT / "skills").list()}
TODAY = dt.date(2026, 12, 8)


async def route(query: str, skill: str, extracted: dict[str, Any]) -> Any:
    """The skill chosen, the model's extraction scripted (repeated for the retries)."""
    model = MockAdapter([json.dumps(extracted)] * 4)
    return await Router(model, today=TODAY).route(
        query, list(SKILLS.values()), chosen=SKILLS[skill]
    )


# --------------------------------------------------------------- numbers as written


@pytest.mark.parametrize(
    ("text", "value", "alt"),
    [
        ("CHF 410.000", 410_000, 410),  # an amount: the dot separates thousands
        ("fr. 4.000", 4_000, 4),
        ("1.414,89 franchi", 1_414.89, None),  # dot thousands, decimal comma
        ("1.250.000", 1_250_000, None),
        ("8.000 km", 8, 8_000),  # a plain number: both readings
        ("0.059", 0.059, None),
        ("7.5 l", 7.5, None),
    ],
)
def test_dot_thousands(text: str, value: float, alt: float | None) -> None:
    m = normalize.find(text)[0]
    assert m.value == pytest.approx(value)
    assert m.alt == (pytest.approx(alt) if alt is not None else None)


def test_ordinals_and_unit_sizes_are_not_values() -> None:
    inputs = {"average_income": 35000, "year": 2027}
    assert unused_numbers(inputs, "Einkommen Fr. 35'000, 2027, inklusive 13. AHV-Rente?") == []
    assert unused_numbers(inputs, "Income 35,000 francs in 2027, 13th pension included") == []
    rate = {"currency": "CNY", "start_year": 2014, "end_year": 2014}
    assert unused_numbers(rate, "Cours moyen en 2014 en francs pour 100 yuans ?") == []
    assert unused_numbers(rate, "Cours moyen en 2014 pour 1 dollar canadien ?") == []
    # A number at the end of a sentence is still a value.
    assert unused_numbers({"year": 2027}, "Ich verdiene 5000. Wie viel AHV im Jahr 2027?") == [5000]


def test_frequencies_and_months_in_words() -> None:
    assert {3.0, 4.0} <= set(implied_numbers("TVA chaque trimestre"))
    assert 12.0 in implied_numbers("mit gleichbleibenden Monatsraten")
    assert 3.0 in implied_numbers("premier paiement en mars")
    assert 5.0 in implied_numbers("erste Zahlung ab Mai")
    assert 5.0 not in implied_numbers("You may pay later")  # "may" is a verb here


# --------------------------------------------------------------- correct extractions


async def test_italian_thousands_are_accepted() -> None:
    decision = await route(
        "Applico l'aliquota saldo del 5,3 % e la mia cifra d'affari 2026 IVA inclusa è di "
        "CHF 410.000. Quanta IVA devo versare?",
        "swiss-vat",
        {"operation": "net_tax_rate_method", "turnover_incl_vat": 410000, "net_tax_rate": 0.053},
    )
    assert decision.status == "ready", decision.clarification


async def test_quarterly_payment_from_march_is_grounded() -> None:
    decision = await route(
        "Plan de trésorerie sur 12 mois à partir de janvier 2027 : solde de départ Fr. 80 000. "
        "Encaissements 55'000 francs par mois. TVA 12 000 CHF par trimestre (premier "
        "paiement en mars). Quel sera le solde à la fin des 12 mois ?",
        "cash-flow-forecast",
        {
            "start": "2027-01-01",
            "opening_balance": 80000,
            "items": [
                {"label": "receipts", "amount": 55000, "direction": "in"},
                {
                    "label": "VAT",
                    "amount": 12000,
                    "direction": "out",
                    "first_month": 3,
                    "every_months": 3,
                },
            ],
        },
    )
    assert decision.status == "ready", decision.clarification


async def test_monthly_premium_wording_fixes_the_period() -> None:
    # The model read the premiums as yearly (silent error of the first run, lamal-10).
    decision = await route(
        "Ma prime mensuelle est de CHF 465 avec la franchise de 300 et de 352.80 francs avec "
        "la franchise de 2000. Je prévois environ CHF 300 de frais médicaux par an. Quel est "
        "le coût annuel total de l'option la moins chère ?",
        "swiss-lamal-deductible",
        {
            "options": [
                {"deductible": 300, "premium": 465},
                {"deductible": 2000, "premium": 352.8},
            ],
            "premium_period": "year",
            "expected_costs": 300,
        },
    )
    assert decision.status == "ready"
    assert decision.inputs["premium_period"] == "month"


# --------------------------------------------------------------- missing data is asked


@pytest.mark.parametrize(
    ("query", "skill", "extracted", "asked"),
    [
        (  # no canton (v2-abs-31): the model chose Vaud
            "Quanti giorni lavorativi ci sono fino alla fine di marzo?",
            "swiss-working-days",
            {"operation": "count", "canton": "VD", "start": "2026-12-08", "end": "2027-03-31"},
            "canton",
        ),
        (  # no dates at all (v2-abs-35)
            "Il mio datore di lavoro mi ha licenziato. Quando finisce il mio contratto?",
            "swiss-notice-period",
            {"employment_start": "2023-01-01", "notice_received": "2026-12-08"},
            "employment_start",
        ),
        (  # "Bâle" is Basel-Stadt or Basel-Landschaft (v2-abs-47)
            "J'habite à Bâle et mon employeur aussi. Combien d'allocations pour un enfant de "
            "6 ans en 2026 ?",
            "swiss-family-allowances",
            {"canton": "BS", "children": [{"age": 6}], "year": 2026},
            "canton",
        ),
        (  # "Appenzell" is two cantons (v2-abs-48)
            "Wie viele Arbeitstage hat der Mai 2027 in Appenzell?",
            "swiss-working-days",
            {"operation": "count", "canton": "AI", "start": "2027-05-01", "end": "2027-05-31"},
            "canton",
        ),
        (  # 30 February does not exist (v2-abs-55): the model moved it to 1 March
            "Ma facture de 4'000 francs était échue le 30 février 2026 et a été payée le "
            "15 juin 2026. Intérêts moratoires ?",
            "swiss-late-interest",
            {"amount": 4000, "start": "2026-03-01", "end": "2026-06-15"},
            "start",
        ),
    ],
)
async def test_invented_dates_and_cantons_are_asked_for(
    query: str, skill: str, extracted: dict[str, Any], asked: str
) -> None:
    decision = await route(query, skill, extracted)
    assert decision.status == "needs_clarification"
    assert asked in (decision.clarification or "")


@pytest.mark.parametrize(
    ("query", "skill", "extracted"),
    [
        (
            "Combien de jours ouvrables dans le canton de Vaud du 1er au 31 mai 2027 ?",
            "swiss-working-days",
            {"operation": "count", "canton": "VD", "start": "2027-05-01", "end": "2027-05-31"},
        ),
        (
            "Facture de CHF 4'000 échue le 30 juin 2026, payée le 15 octobre 2026. Intérêts ?",
            "swiss-late-interest",
            # The day after the due date is the first day of default.
            {"amount": 4000, "start": "2026-07-01", "end": "2026-10-15"},
        ),
        (
            "Wie viele Arbeitstage hat der Mai 2027 im Kanton Appenzell Innerrhoden?",
            "swiss-working-days",
            {"operation": "count", "canton": "AI", "start": "2027-05-01", "end": "2027-05-31"},
        ),
    ],
)
async def test_named_dates_and_cantons_pass(
    query: str, skill: str, extracted: dict[str, Any]
) -> None:
    decision = await route(query, skill, extracted)
    assert decision.status == "ready", decision.clarification


def test_request_days() -> None:
    days = request_day_set("payée le 15 juin 2026, échue fin mars", TODAY)
    assert {dt.date(2026, 6, 15), dt.date(2026, 6, 16), TODAY} <= days
    assert {dt.date(2026, 3, 31), dt.date(2027, 3, 31)} <= days  # "fin mars", no year
    invalid = request_day_set("échue le 30 février 2026", TODAY)
    assert not any(d.month in (2, 3) for d in invalid)


# --------------------------------------------------------------- routing rules


@pytest.mark.parametrize(
    ("query", "skill", "expected"),
    [
        (
            "Crédit de 40'000 francs, taux 6,5%, 4 ans : combien par mois ?",
            "leasing-or-loan",
            False,
        ),
        ("Leasing à 450 francs par mois ou crédit à 6 % ?", "leasing-or-loan", True),
        (
            "Was wird aus Fr. 50'000 nach 10 Jahren bei 3% (vierteljährlich verzinst)?",
            "cash-flow-forecast",
            False,
        ),  # fmt: skip
        ("Liquiditätsplan für 12 Monate ab Januar 2027", "cash-flow-forecast", True),
        (
            "Slope of the least-squares line of y = [1, 2] on x = [3, 4]?",
            "csv-data-analyzer",
            False,
        ),  # fmt: skip
        ("Analizza questo file CSV", "csv-data-analyzer", True),
        (
            "Quanto pagherò di imposta alla fonte a Lugano con 6'000 franchi al mese?",
            "swiss-payroll",
            False,
        ),  # fmt: skip
        ("Wie hoch ist die Quellensteuer auf 6000 Franken?", "swiss-payroll-batch", False),
        ("Quel est mon salaire net pour CHF 6'000 brut par mois ?", "swiss-payroll", True),
    ],
)
def test_routing_rules(query: str, skill: str, expected: bool) -> None:
    assert offered(query, SKILLS[skill]) is expected


async def test_excluded_skill_is_not_offered_to_the_model() -> None:
    model = MockAdapter(["none"])
    decision = await Router(model, today=TODAY).select(
        "Quanto pagherò di imposta alla fonte a Lugano con un salario di 6'000 franchi?",
        list(SKILLS.values()),
    )
    assert decision.status == "no_match"
    assert "swiss-payroll" not in decision.candidates
    # Withholding tax is out of scope: declined before any model call (test_shortlist.py).
    assert model.requests == [] and decision.reason is not None
    assert "out of scope" in decision.reason


# --------------------------------------------------------------- the v2 tasks

V2 = ROOT / "benchmarks" / "v2"
DEV = [json.loads(line) for line in (V2 / "dev.jsonl").open(encoding="utf-8")]
# Published after its first run, so no longer blind (docs/benchmark-v2.md).
HELDOUT = [json.loads(line) for line in (V2 / "heldout.jsonl").open(encoding="utf-8")]
TASKS = {t["id"]: t for t in DEV + HELDOUT}
# Hand-written inputs that state more than the request: an age the coordinated salary does
# not need and a year the minimum holidays do not depend on. A correct extraction leaves
# them out.
EXTRA = {
    **{f"v2-pay-{n}": "age" for n in (19, 20, 21, 22)},
    **{f"v2-emp-{n}": "year" for n in range(15, 21)},
}
# A hypothetical reference rate the rent skill cannot take (known before the first run):
# the router rightly asks.
ASKS = {f"v2-house-{n}" for n in (18, 19, 20, 21)}
VALUE_TASKS = sorted(i for i, t in TASKS.items() if t["expect"] == "value" and t.get("qa_inputs"))


@pytest.mark.parametrize("task_id", VALUE_TASKS)
async def test_v2_extractions_are_accepted(task_id: str) -> None:
    """Replay of all 332 v2 value tasks: the hand-written inputs, given as the model's
    extraction, pass every check. Before these fixes 34 were refused (6 of the 83 dev ones)."""
    task = TASKS[task_id]
    inputs = {k: v for k, v in task["qa_inputs"].items() if k != EXTRA.get(task_id)}
    decision = await route(task["query"], task["peritus"]["skill"], inputs)
    expected = "needs_clarification" if task_id in ASKS else "ready"
    assert decision.status == expected, decision.clarification


def _numeric_paths(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    if isinstance(value, bool):
        return []
    if isinstance(value, int | float):
        return [path]
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _numeric_paths(v, (*path, k))]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in _numeric_paths(v, (*path, i))]
    return []


async def test_invented_numbers_are_still_refused_on_the_dev_split() -> None:  # 247 cases
    """Each numeric input of each dev task changed to a value the request does not state
    must still be refused: the relaxed number check opens no hole."""
    passed = []
    for task in DEV:
        if task["expect"] != "value" or not task.get("qa_inputs"):
            continue
        for path in _numeric_paths(task["qa_inputs"]):
            inputs = json.loads(json.dumps(task["qa_inputs"]))
            node = inputs
            for key in path[:-1]:
                node = node[key]
            old = node[path[-1]]
            if old in (0, 1):
                continue
            node[path[-1]] = round(old * 1.37, 2) if isinstance(old, float) else int(old * 1.37) + 1
            decision = await route(task["query"], task["peritus"]["skill"], inputs)
            if decision.status == "ready":
                passed.append((task["id"], path))
    assert passed == []
