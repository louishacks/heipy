"""Wave 2 of the showcase skills (citizens): dates, work, housing, health, pensions, car."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.bench import resolve
from peritus.errors import ToolError
from peritus.tools import default_registry, employment, workdays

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


# --------------------------------------------------------------------------- notice period


def notice(**request) -> employment.NoticeResult:
    req = employment.NoticeRequest(**request)
    result = employment.notice_period(req)
    check = employment.verify_notice(employment.NoticeVerifyInput(request=req, computed=result))
    assert check.consistent, check
    return result


@pytest.mark.parametrize(
    ("received", "months", "end"),
    [
        (D(2027, 1, 15), 2, D(2027, 3, 31)),
        (D(2027, 1, 31), 2, D(2027, 3, 31)),  # reaches the other party the day before
        (D(2027, 2, 1), 2, D(2027, 4, 30)),
        (D(2027, 11, 30), 3, D(2028, 2, 29)),
    ],
)
def test_first_term(received: dt.date, months: int, end: dt.date) -> None:
    assert employment.first_term(received, months, True) == end


def test_notice_by_year_of_service() -> None:
    assert notice(employment_start="2026-11-01", notice_received="2027-01-20").end_date == D(
        2027, 2, 28
    )
    r = notice(employment_start="2015-01-01", notice_received="2027-01-20")
    assert r.year_of_service == 13 and r.notice == "3 month(s)" and r.end_date == D(2027, 4, 30)
    agreed = notice(employment_start="2015-01-01", notice_received="2027-01-20", notice_months=6)
    assert agreed.end_date == D(2027, 7, 31)


def test_probation_and_void_notice() -> None:
    p = notice(employment_start="2027-01-04", notice_received="2027-01-20")
    assert p.in_probation and p.end_date == D(2027, 1, 27)
    void = notice(
        employment_start="2020-06-01",
        notice_received="2027-02-15",
        incapacities=[{"start": "2027-02-10", "end": "2027-03-05"}],
    )
    assert not void.notice_valid and void.end_date is None


def test_illness_suspends_only_employer_notice() -> None:
    sick = [{"start": "2027-02-10", "end": "2027-03-05"}]
    by_employer = notice(
        employment_start="2020-06-01", notice_received="2027-01-29", incapacities=sick
    )
    assert by_employer.suspended_days == 24 and by_employer.end_date == D(2027, 4, 30)
    by_employee = notice(
        employment_start="2020-06-01",
        notice_received="2027-01-29",
        incapacities=sick,
        terminated_by="employee",
    )
    assert by_employee.end_date == D(2027, 3, 31)
    # first year: 30 days of protection at most
    long = notice(
        employment_start="2026-10-01",
        notice_received="2027-01-10",
        incapacities=[{"start": "2027-01-20", "end": "2027-06-30"}],
    )
    # the period counted back from 28.2 starts on 1.2; protection 20.1-18.2 -> 18 days in it
    assert long.protection_days == 30 and long.suspended_days == 18
    assert long.end_date == D(2027, 3, 31)


# --------------------------------------------------------------------------- holidays


def holidays(**request) -> employment.VacationResult:
    req = employment.VacationRequest(**request)
    result = employment.vacation(req)
    check = employment.verify_vacation(employment.VacationVerifyInput(request=req, computed=result))
    assert check.consistent, check
    return result


def test_holiday_entitlement() -> None:
    assert holidays(year=2027).entitlement_days == 20
    assert holidays(year=2027, age=20).entitlement_days == 25
    assert holidays(year=2027, start="2027-04-01").entitlement_days == 15
    assert holidays(year=2027, end="2027-06-15").entitlement_days == pytest.approx(20 * 5.5 / 12)
    assert holidays(year=2027, contract_weeks=5, days_per_week=2.5).full_year_days == 12.5
    low = holidays(year=2027, contract_days=15)
    assert low.full_year_days == 20 and any("below" in a for a in low.assumptions)


def test_holiday_reductions() -> None:
    assert holidays(year=2027, fault_months=1).reduction_days == 0
    assert holidays(year=2027, fault_months=2).reduction_days == pytest.approx(20 * 2 / 12)
    assert holidays(year=2027, no_fault_months=1).reduction_days == 0
    assert holidays(year=2027, pregnancy_months=3).reduction_days == pytest.approx(20 / 12)
    left = holidays(year=2027, days_taken=12)
    assert left.remaining_days == 8 and left.result == 8


# --------------------------------------------------------------------------- skills

MODELS = {
    "swiss-working-days": (workdays.CalculateInput, workdays.WorkdaysResult),
    "swiss-notice-period": (employment.NoticeRequest, employment.NoticeResult),
    "swiss-vacation-days": (employment.VacationRequest, employment.VacationResult),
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
    "w2-np-01": {"employment_start": "2022-03-01", "notice_received": "2027-01-15"},
    "w2-np-02": {
        "employment_start": "2026-11-01",
        "notice_received": "2027-01-20",
        "terminated_by": "employee",
    },
    "w2-np-03": {"employment_start": "2027-01-04", "notice_received": "2027-01-20"},
    "w2-np-04": {
        "employment_start": "2020-06-01",
        "notice_received": "2027-01-29",
        "incapacities": [{"start": "2027-02-10", "end": "2027-03-05"}],
    },
    "w2-va-01": {"year": 2027, "start": "2027-04-01"},
    "w2-va-02": {"year": 2027, "age": 19, "days_per_week": 4},
    "w2-va-03": {"year": 2027, "contract_days": 25, "no_fault_months": 3},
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
