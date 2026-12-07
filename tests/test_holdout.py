"""The held-out tasks agree with the skills given correct, hand-written inputs, so a miss in
a live run comes from reading the request, not from the expected value."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.bench import resolve
from peritus.tools import default_registry

ROOT = Path(__file__).resolve().parents[1]
T = {
    t["id"]: t
    for t in map(json.loads, (ROOT / "benchmarks" / "tasks-holdout.jsonl").open(encoding="utf-8"))
}
INPUTS = {
    "h-fin-01": {
        "operation": "future_value",
        "annual_rate": 0.03,
        "years": 30,
        "periodic_payment": 250,
        "payments_per_year": 12,
    },
    "h-fin-02": {
        "operation": "present_value",
        "future_value": 40000,
        "annual_rate": 0.025,
        "years": 8,
    },
    "h-fin-03": {
        "operation": "future_value",
        "present_value": 15000,
        "annual_rate": 0.04,
        "years": 10,
        "periodic_payment": 2000,
    },
    "h-fin-04": {
        "operation": "compound_interest",
        "principal": 8000,
        "annual_rate": 0.018,
        "years": 6,
        "compounding_per_year": 4,
    },
    "h-fin-05": {"operation": "growth_rate", "start_value": 72000, "end_value": 81000, "years": 5},
    "h-fin-06": {
        "operation": "inflation_adjustment",
        "amount": 250,
        "direction": "future_cost",
        "annual_inflation_rate": 0.012,
        "years": 9,
    },
    "h-fin-07": {
        "operation": "future_value",
        "annual_rate": 0.02,
        "years": 18,
        "periodic_payment": 100,
        "payments_per_year": 12,
        "payment_timing": "begin",
    },
    "h-fin-08": {
        "operation": "inflation_adjustment",
        "amount": 50000,
        "annual_inflation_rate": 0.015,
        "years": 20,
    },
    "h-vat-01": {
        "operation": "add_vat",
        "amount": 320,
        "category": "reduced",
        "date": "2026-04-01",
    },
    "h-vat-02": {
        "operation": "extract_vat",
        "amount": 412.5,
        "category": "reduced",
        "date": "2026-02-01",
    },
    "h-vat-03": {
        "operation": "extract_vat",
        "amount": 540,
        "category": "accommodation",
        "date": "2022",
    },
    "h-vat-04": {"operation": "add_vat", "amount": 3850, "date": "2023"},
    "h-vat-05": {"operation": "registration_check", "annual_turnover": 85000, "date": "2026"},
    "h-vat-06": {"operation": "registration_check", "annual_turnover": 135000, "date": "2026"},
    "h-vat-07": {
        "operation": "effective_method",
        "sales": [
            {"amount": 30000, "includes_vat": False},
            {"amount": 12000, "category": "reduced", "includes_vat": False},
        ],
        "input_tax": 1100,
        "date": "2026-03-31",
    },
    "h-pay-01": {
        "gross_salary": 5200,
        "period": "month",
        "salaries_per_year": 12,
        "age": 51,
        "year": 2026,
    },
    "h-pay-02": {"gross_salary": 24000, "period": "year", "year": 2026},
    "h-pay-03": {"gross_salary": 190000, "period": "year", "age": 44, "year": 2026},
    "h-pay-04": {
        "gross_salary": 4800,
        "period": "month",
        "salaries_per_year": 13,
        "age": 26,
        "year": 2026,
    },
    "h-pay-05": {"gross_salary": 120000, "period": "year", "age": 60, "year": 2026},
    "h-qr-01": {
        "operation": "create_reference",
        "kind": "qrr",
        "base": "21000000000313947143000901",
    },
    "h-qr-02": {
        "operation": "create_reference",
        "kind": "qrr",
        "base": "00000000000000202612000457",
    },
    "h-qr-03": {"operation": "create_reference", "kind": "scor", "base": "KUNDE4711"},
    "h-sta-01": {"operation": "describe", "values": [48, 52, 47, 61, 55, 50, 58, 49, 53]},
    "h-sta-02": {"operation": "describe", "values": [48, 52, 47, 61, 55, 50, 58, 49, 53]},
    "h-sta-03": {
        "operation": "correlation",
        "x": [1, 2, 3, 4, 5, 6],
        "y": [2.0, 4.1, 5.9, 8.3, 9.8, 12.1],
    },
    "h-calc-01": {"expression": "(1250.40 + 389.75) * 3 - 412.15"},
    "h-calc-02": {"expression": "2348.60 * 0.175 + 125"},
}


def runtime() -> Runtime:
    return Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)


@pytest.mark.parametrize("task_id", sorted(INPUTS))
async def test_expected_values_match_the_skills(task_id: str) -> None:
    task = T[task_id]
    result = await runtime().run_skill(task["peritus"]["skill"], INPUTS[task_id], explain=False)
    value = resolve(result.data, task["peritus"]["path"]) * task["peritus"]["scale"]
    assert value == pytest.approx(task["expected"]["value"], abs=task["expected"]["abs_tol"] + 1e-9)


async def test_unofficial_net_tax_rate_is_declined() -> None:
    assert T["h-vat-08"]["expected"]["value"] is None
    inputs = {
        "operation": "net_tax_rate_method",
        "turnover_incl_vat": 420000,
        "net_tax_rate": 0.051,
        "date": "2026",
    }
    result = await runtime().run_skill("swiss-vat", inputs, explain=False)
    assert result.status == "failed"


def test_every_numeric_task_is_checked() -> None:
    numeric = {i for i, t in T.items() if t["expected"]["value"] is not None}
    assert numeric == set(INPUTS)
