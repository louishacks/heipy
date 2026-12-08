from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry, catalog, prefill
from peritus.errors import PeritusError
from peritus.models import MockAdapter
from peritus.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def runtime(replies: list) -> tuple[Runtime, MockAdapter]:
    model = MockAdapter(replies)
    return Runtime(
        SkillRegistry.discover(SKILLS), default_registry(), model, retry_delay_s=0
    ), model


@pytest.fixture(scope="module")
def registry() -> SkillRegistry:
    return SkillRegistry.discover(SKILLS)


async def test_clean_request_is_ready_and_runs_nothing() -> None:
    rt, model = runtime(
        [
            "financial-calculator",
            json.dumps(
                {
                    "operation": "compound_interest",
                    "principal": 10000,
                    "annual_rate": 0.05,
                    "years": 20,
                    "compounding_per_year": 12,
                }
            ),
        ]
    )
    draft = await rt.prefill("10'000 CHF à 5 % pendant 20 ans, intérêts composés mensuellement")
    assert draft.status == "review"  # currency left to its default
    assert [d.kind for d in draft.doubts] == ["defaults"]
    assert draft.skill == "financial-calculator" and draft.operation == "compound_interest"
    origins = {f.path: (f.origin, f.evidence) for f in draft.fields}
    assert origins["principal"] == ("request", "10'000 CHF")
    assert origins["annual_rate"] == ("request", "5 %")
    assert origins["compounding_per_year"] == ("request", "frequency stated in words")
    assert origins["currency"][0] == "default"
    assert draft.display["annual_rate"] == 5.0 and draft.values["annual_rate"] == 0.05
    assert len(model.requests) == 2  # select + extract, no explanation, no tool call
    assert draft.form is not None and draft.form.operation == "compound_interest"
    assert draft.lang == "fr"  # the Playground answers in the language of the request


async def test_value_without_evidence_is_flagged() -> None:
    rt, _ = runtime(
        [
            "swiss-vat",
            json.dumps({"operation": "add_vat", "amount": 1000, "category": "reduced"}),
        ]
    )
    draft = await rt.prefill("TVA sur 1000 francs au 1er mars 2025")
    by = {f.path: f for f in draft.fields}
    assert by["category"].origin == "model"  # nothing in the request says "reduced"
    assert by["date"].origin == "request" and by["date"].value == "2025-03-01"
    kinds = {d.kind for d in draft.doubts}
    assert "unsupported" in kinds and "repaired" in kinds  # the date was filled by Python
    unsupported = next(d for d in draft.doubts if d.kind == "unsupported")
    assert unsupported.fields == ["category"]


async def test_lexicon_value_names_its_term() -> None:
    rt, _ = runtime(
        [
            "swiss-vat",
            json.dumps(
                {"operation": "add_vat", "amount": 50, "category": "normal", "date": "2026-01-15"}
            ),
        ]
    )
    draft = await rt.prefill("TVA sur 50 francs de livres le 15.01.2026")
    by = {f.path: f for f in draft.fields}
    assert (by["category"].origin, by["category"].value, by["category"].evidence) == (
        "lexicon",
        "reduced",
        "livres",
    )


async def test_invented_value_gives_a_partial_draft() -> None:
    invented = {"operation": "compound_interest", "principal": 10000, "annual_rate": 0.05}
    invented["years"] = 10
    rt, _ = runtime(["financial-calculator"] + [json.dumps(invented)] * 3)
    draft = await rt.prefill("10'000 CHF à 5 %, combien à la fin ?")
    assert draft.status == "review"
    unsupported = next(d for d in draft.doubts if d.kind == "unsupported")
    assert unsupported.fields == ["years"]
    assert any(d.kind == "retried" for d in draft.doubts)
    assert draft.values["principal"] == 10000


async def test_failed_extraction_still_shows_the_form() -> None:
    rt, _ = runtime(["not json"] * 4)
    draft = await rt.prefill("mon salaire", skill="swiss-payroll")
    assert draft.form is not None and draft.values == {}
    missing = next(d for d in draft.doubts if d.kind == "missing")
    assert missing.fields == ["gross_salary"]


async def test_chosen_skill_skips_selection() -> None:
    rt, model = runtime([json.dumps({"gross_salary": 6500, "period": "month", "year": 2026})])
    draft = await rt.prefill("salaire brut 6500 par mois en 2026", skill="swiss-payroll")
    assert draft.skill == "swiss-payroll" and len(model.requests) == 1
    assert draft.steps[0].id == "route_extract"
    assert draft.reason == "chosen by the user"


async def test_no_match() -> None:
    rt, _ = runtime(["none"])
    draft = await rt.prefill("Quelle est la capitale de l'Australie ?")
    assert draft.status == "no_match" and draft.form is None and draft.values == {}


async def test_prefill_needs_a_model() -> None:
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), None)
    with pytest.raises(PeritusError):
        await rt.prefill("x")


def test_provenance_of_documents_and_tables(registry) -> None:
    form = catalog.form(registry.get("swiss-vat"), "effective_method")
    values = {
        "operation": "effective_method",
        "sales": [{"amount": 1200.5, "category": "normal"}, {"amount": 99, "category": "reduced"}],
        "input_tax": 40,
    }
    text = "Ventes: 1'200.50 (normal); 99.00 (reduced). Impôt préalable: 40.-"
    fields = prefill.provenance(form, values, text, origin="document", today=dt.date(2026, 1, 1))
    by = {f.path: f for f in fields}
    assert by["sales/0/amount"].origin == "document" and by["sales/0/amount"].evidence == "1'200.50"
    assert by["sales/1/category"].evidence == "reduced"
    assert by["input_tax"].origin == "document"
    assert by["date"].origin == "default"


def test_expression_numbers_are_checked(registry) -> None:
    form = catalog.form(registry.get("exact-calculator"))
    ok = prefill.provenance(form, {"expression": "1250.4 * 7.7%"}, "7,7 % de 1'250.40")
    assert ok[0].origin == "request"
    bad = prefill.provenance(form, {"expression": "1250.4 * 8.1%"}, "7,7 % de 1'250.40")
    assert bad[0].origin == "model"


def test_edits() -> None:
    before = {"amount": 100, "sales": [{"amount": 1}], "category": "normal"}
    after = {"amount": 120, "sales": [{"amount": 1}], "date": "2026-01-01"}
    assert prefill.edits(before, after) == ["amount", "category", "date"]
    assert prefill.edits(before, before) == []
