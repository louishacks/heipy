"""The third task set agrees with the skills given correct, hand-written inputs."""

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
    for t in map(json.loads, (ROOT / "benchmarks" / "tasks-third.jsonl").open(encoding="utf-8"))
}
INPUTS = {
    "t-fin-01": {
        "operation": "compound_interest",
        "principal": 12000,
        "annual_rate": 0.022,
        "years": 9,
    },
    "t-fin-02": {
        "operation": "present_value",
        "future_value": 60000,
        "annual_rate": 0.03,
        "years": 12,
    },
    "t-fin-03": {
        "operation": "future_value",
        "annual_rate": 0.035,
        "years": 20,
        "periodic_payment": 400,
        "payments_per_year": 12,
    },
    "t-fin-04": {
        "operation": "future_value",
        "present_value": 5000,
        "annual_rate": 0.028,
        "years": 8,
        "periodic_payment": 1200,
    },
    "t-fin-05": {
        "operation": "inflation_adjustment",
        "amount": 2000,
        "annual_inflation_rate": 0.011,
        "years": 15,
    },
    "t-fin-06": {
        "operation": "growth_rate",
        "start_value": 2400000,
        "end_value": 3100000,
        "years": 4,
    },
    "t-fin-07": {
        "operation": "present_value",
        "future_value": 25000,
        "annual_rate": 0.045,
        "years": 6,
    },
    "t-fin-08": {
        "operation": "future_value",
        "annual_rate": 0.02,
        "years": 10,
        "periodic_payment": 150,
        "payments_per_year": 4,
        "payment_timing": "begin",
    },
    "t-vat-01": {
        "operation": "extract_vat",
        "amount": 4.8,
        "category": "reduced",
        "date": "2026-03-01",
    },
    "t-vat-02": {"operation": "add_vat", "amount": 5600, "date": "2026-01-15"},
    "t-vat-03": {
        "operation": "add_vat",
        "amount": 320,
        "category": "accommodation",
        "date": "2025",
    },
    "t-vat-04": {"operation": "extract_vat", "amount": 2154, "date": "2021"},
    "t-vat-05": {"operation": "registration_check", "annual_turnover": 98000, "date": "2026"},
    "t-vat-06": {
        "operation": "net_tax_rate_method",
        "turnover_incl_vat": 260000,
        "net_tax_rate": 0.062,
        "date": "2026",
    },
    "t-vat-07": {
        "operation": "effective_method",
        "sales": [{"amount": 20000, "includes_vat": False}],
        "input_tax": 900,
        "date": "2026",
    },
    "t-pay-01": {
        "gross_salary": 8200,
        "period": "month",
        "salaries_per_year": 12,
        "age": 40,
        "year": 2026,
    },
    "t-pay-02": {"gross_salary": 52000, "period": "year", "age": 33, "year": 2026},
    "t-pay-03": {
        "gross_salary": 3900,
        "period": "month",
        "salaries_per_year": 13,
        "age": 27,
        "year": 2026,
    },
    "t-pay-04": {"gross_salary": 70000, "period": "year", "age": 36, "year": 2026},
    "t-pay-05": {"gross_salary": 9500, "period": "month", "salaries_per_year": 12, "year": 2026},
    "t-qr-01": {
        "operation": "create_reference",
        "kind": "qrr",
        "base": "00000000000000000000098765",
    },
    "t-qr-02": {"operation": "create_reference", "kind": "scor", "base": "FACT2026X17"},
    "t-qr-03": {
        "operation": "create_reference",
        "kind": "qrr",
        "base": "12345678901234567890123456",
    },
    "t-sta-01": {"operation": "describe", "values": [3.2, 4.8, 5.1, 2.9, 6.3, 4.4]},
    "t-sta-02": {"operation": "regression", "x": [1, 2, 3, 4, 5], "y": [10, 12, 15, 19, 22]},
    "t-sta-03": {"operation": "describe", "values": [120, 95, 143, 110, 132, 101]},
    "t-calc-01": {"expression": "3450 / 12 + 0.175 * 800"},
    "t-calc-02": {"expression": "2875.40 - 1099.95 + 312.10"},
}


@pytest.mark.parametrize("task_id", sorted(INPUTS))
async def test_expected_values_match_the_skills(task_id: str) -> None:
    task = T[task_id]
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    result = await rt.run_skill(task["peritus"]["skill"], INPUTS[task_id], explain=False)
    value = resolve(result.data, task["peritus"]["path"]) * task["peritus"]["scale"]
    assert value == pytest.approx(task["expected"]["value"], abs=task["expected"]["abs_tol"] + 1e-9)


def test_every_numeric_task_is_checked() -> None:
    assert {i for i, t in T.items() if t["expected"]["value"] is not None} == set(INPUTS)
