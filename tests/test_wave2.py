"""Wave 2 of the showcase skills (citizens): dates, work, housing, health, pensions, car."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.bench import resolve
from peritus.errors import ToolError
from peritus.tools import default_registry, workdays

ROOT = Path(__file__).resolve().parents[1]
D = dt.date
SKILLS = SkillRegistry.discover(ROOT / "skills")


def runtime() -> Runtime:
    return Runtime(SKILLS, default_registry(), None)


# --------------------------------------------------------------------------- working days


def test_cantonal_holidays() -> None:
    assert D(2027, 9, 20) in workdays.public_holidays("VD", 2027)  # Lundi du Jeûne
    assert D(2027, 12, 31) in workdays.public_holidays("GE", 2027)  # Restauration
    assert D(2027, 3, 26) not in workdays.public_holidays("TI", 2027)  # no Good Friday
    assert D(2027, 1, 2) not in workdays.public_holidays("ZH", 2027)  # customary only
    with pytest.raises(ToolError, match="canton"):
        workdays.public_holidays("XX", 2027)


def test_count_and_add() -> None:
    assert workdays.count_working_days(D(2027, 5, 1), D(2027, 5, 31), "VD") == 19
    assert workdays.add_working_days(D(2027, 12, 20), 10, "ZH") == D(2028, 1, 3)
    assert workdays.add_working_days(D(2028, 1, 3), -10, "ZH") == D(2027, 12, 20)
    assert workdays.add_working_days(D(2027, 12, 25), 0, "ZH") == D(2027, 12, 27)
    extra = frozenset({D(2027, 5, 7)})
    assert workdays.count_working_days(D(2027, 5, 1), D(2027, 5, 31), "VD", extra) == 18


@pytest.mark.parametrize(
    "inputs",
    [
        {"operation": "count", "canton": "GE", "start": "2027-12-01", "end": "2027-12-31"},
        {"operation": "add", "canton": "TI", "start": "2027-06-25", "days": 3},
        {"operation": "add", "canton": "BE", "start": "2027-01-04", "days": -2},
        {
            "operation": "count",
            "canton": "VD",
            "start": "2027-05-01",
            "end": "2027-05-31",
            "extra_holidays": [{"date": "2027-05-07"}],
        },
    ],
)
async def test_working_days_skill(inputs: dict) -> None:
    result = await runtime().run_skill("swiss-working-days", inputs)
    assert result.status == "success", result.error


# --------------------------------------------------------------------------- skills

MODELS = {
    "swiss-working-days": (workdays.CalculateInput, workdays.WorkdaysResult),
}


@pytest.mark.parametrize("skill", sorted(MODELS))
def test_schemas_match_the_tool_models(skill: str) -> None:
    for name, model in zip(("input.json", "output.json"), MODELS[skill], strict=True):
        on_disk = json.loads((ROOT / "skills" / skill / "schemas" / name).read_text())
        assert on_disk == model.model_json_schema(), name


EXAMPLES = sorted(p for s in MODELS for p in (ROOT / "skills" / s / "examples").glob("*.json"))


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda p: f"{p.parent.parent.name}/{p.stem}")
async def test_skill_runs_without_a_model(example: Path) -> None:
    result = await runtime().run_skill(example.parent.parent.name, json.loads(example.read_text()))
    assert result.status == "success", result.error


# --------------------------------------------------------------------------- benchmark

TASKS = {
    t["id"]: t
    for t in map(json.loads, (ROOT / "benchmarks" / "tasks-wave2.jsonl").open(encoding="utf-8"))
}
INPUTS = {
    "w2-wd-01": {"operation": "count", "canton": "VD", "start": "2027-05-01", "end": "2027-05-31"},
    "w2-wd-02": {"operation": "count", "canton": "ZH", "start": "2027-12-01", "end": "2027-12-31"},
    "w2-wd-03": {"operation": "count", "canton": "GE", "start": "2027-12-01", "end": "2027-12-31"},
    "w2-wd-04": {"operation": "count", "canton": "TI", "start": "2027-06-01", "end": "2027-06-30"},
}


def test_every_built_task_has_inputs() -> None:
    built = {s.name for s in SKILLS.list()}
    scored = {
        k
        for k, t in TASKS.items()
        if t["expected"]["value"] is not None and t["peritus"]["skill"] in built
    }
    assert scored == set(INPUTS)


@pytest.mark.parametrize("task_id", sorted(INPUTS))
async def test_task_agrees_with_the_skill(task_id: str) -> None:
    t = TASKS[task_id]
    result = await runtime().run_skill(t["peritus"]["skill"], INPUTS[task_id])
    assert result.status == "success", result.error
    got = resolve(result.data, t["peritus"]["path"])
    assert abs(got - t["expected"]["value"]) <= t["expected"]["abs_tol"], (got, t["expected"])
