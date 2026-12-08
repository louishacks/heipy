"""The shortlist (the skills the model may pick from) and the out-of-scope check.

Replayed offline on every benchmark request with a reference skill: the reference skill
must be among the 5 skills offered to the model, and no request that has an answer may be
declined as out of scope.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from peritus import SkillRegistry
from peritus.models import MockAdapter
from peritus.routing import Router, offered, out_of_scope, shortlist

ROOT = Path(__file__).resolve().parents[1]
SKILLS = SkillRegistry.discover(ROOT / "skills").list()
LIMIT = Router(MockAdapter([])).max_candidates


def _requests() -> list[tuple[str, str, str | None, str]]:
    """(id, query, reference skill, expected outcome) of every committed benchmark task
    and end-to-end case."""
    files = sorted((ROOT / "benchmarks").glob("tasks*.jsonl")) + sorted(
        (ROOT / "benchmarks" / "v2").glob("*.jsonl")
    )
    rows = []
    for path in files:
        for line in path.open(encoding="utf-8"):
            task = json.loads(line)
            expect = task.get("expect") or (
                "decline" if task["expected"].get("value") is None else "value"
            )
            skill = (task.get("peritus") or {}).get("skill")
            rows.append((task["id"], task["query"], skill, expect))
    cases = yaml.safe_load((ROOT / "tests" / "data" / "e2e_cases.yaml").read_text("utf-8"))
    rows += [(f"{c['skill']}/{c['lang']}", c["query"], c["skill"], "value") for c in cases]
    return rows


REQUESTS = _requests()


def candidates(query: str) -> list[str]:
    return [s.name for s in shortlist(query, [s for s in SKILLS if offered(query, s)], LIMIT)]


def test_the_model_chooses_among_five_skills() -> None:
    assert LIMIT == 5


def test_reference_skill_is_always_shortlisted() -> None:
    """653 requests (v2: 332). With the plain word count and 12 candidates, 7 reference
    skills were left out; with 5 candidates, 30 (v2: 18)."""
    with_skill = [(i, q, s) for i, q, s, _ in REQUESTS if s]
    assert len(with_skill) > 600
    missed = [(i, s, candidates(q)) for i, q, s in with_skill if s not in candidates(q)]
    assert missed == []


@pytest.mark.parametrize(
    ("query", "skill"),
    [
        # Compound German words: "Jahresteuerung" holds "Teuerung".
        ("Wie hoch war die Jahresteuerung 2024?", "swiss-economic-indicators"),
        # Short requests with no subject word still reach the calculation they imply.
        ("CHF 10'000 after 20 years at 5%?", "financial-calculator"),
        ("10'000 CHF à 5 %, combien à la fin ?", "financial-calculator"),
        ("Wie viel sind 7 % von 3'245.13?", "exact-calculator"),
        # "CHF" is in nearly every request: it does not pull the exchange-rate skill up.
        ("Total de 6'269.99 CHF et 32,42 CHF ?", "exact-calculator"),
    ],
)
def test_short_requests(query: str, skill: str) -> None:
    assert skill in candidates(query)[:2]


def test_out_of_scope_never_declines_a_request_that_has_an_answer() -> None:
    wrong = [(i, q) for i, q, _, expect in REQUESTS if expect != "decline" and out_of_scope(q)]
    assert wrong == []


@pytest.mark.parametrize(
    ("query", "subject"),
    [
        ("Quanto pagherò di imposta alla fonte a Lugano?", "income, wealth and property taxes"),
        ("Wie hoch ist die Grundstückgewinnsteuer in Zürich?", "income, wealth and property taxes"),
        (
            "Combien d'impôts cantonaux vais-je payer à Lausanne ?",
            "income, wealth and property taxes",
        ),
        ("How much customs duty on an e-bike from Germany?", "customs duties"),
        ("What's the share price of Nestlé right now?", "share prices"),
        ("Che tempo farà domani a Bellinzona?", "weather"),
        ("Wie viel Arbeitslosengeld bekomme ich?", "unemployment benefits"),
        ("Qual è il salario minimo legale in Ticino?", "minimum wages"),
    ],
)
def test_out_of_scope_subjects(query: str, subject: str) -> None:
    assert out_of_scope(query) == subject


@pytest.mark.parametrize(
    "query",
    [
        "Quelle TVA sur une facture de 1'000 francs ?",  # VAT is in scope
        "Mehrwertsteuer auf 540 Franken?",
        "Wie viel Zins zahle ich auf CHF 10'000?",
        "Il tempo di preavviso è di 3 mesi?",  # "tempo" alone is not the weather
    ],
)
def test_in_scope_requests_are_not_declined(query: str) -> None:
    assert out_of_scope(query) is None


async def test_out_of_scope_is_declined_without_a_model_call() -> None:
    model = MockAdapter([])
    decision = await Router(model).select("Prévisions météo pour Genève demain ?", SKILLS)
    assert decision.status == "no_match" and decision.candidates == []
    assert decision.reason == "out of scope: no skill covers weather"
    assert model.requests == []
