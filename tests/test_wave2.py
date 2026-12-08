"""Wave 2 of the showcase skills (citizens): dates, work, housing, health, pensions, car."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.bench import resolve
from peritus.errors import ToolError
from peritus.tools import default_registry, employment, family, household, workdays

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


# --------------------------------------------------------------------------- household


def test_mortgage_burden_and_max_price() -> None:
    r = household.mortgage(
        household.MortgageRequest(price=900000, equity=200000, gross_income=150000)
    )
    assert r.yearly_costs == 50666.67 and r.affordable is False and r.equity_ok
    m = household.mortgage(household.MortgageRequest(equity=250000, gross_income=120000))
    assert m.max_price == 841216.22 and m.max_price_limited_by == "income"
    # no amortisation piece: price at most 3 x equity
    low = household.mortgage(household.MortgageRequest(equity=300000, gross_income=80000))
    assert low.max_price == pytest.approx((80000 / 3 + 0.05 * 300000) / 0.06, abs=0.01)
    capped = household.mortgage(household.MortgageRequest(equity=50000, gross_income=300000))
    assert capped.max_price == 250000 and capped.max_price_limited_by == "equity"
    for req, res in (
        (household.MortgageRequest(price=900000, equity=200000, gross_income=150000), r),
        (household.MortgageRequest(equity=50000, gross_income=300000), capped),
    ):
        v = household.verify_mortgage(household.MortgageVerifyInput(request=req, computed=res))
        assert v.consistent, v


def test_lamal_rules() -> None:
    req = household.LamalRequest(
        options=[{"deductible": 300, "premium": 4800}, {"deductible": 2500, "premium": 3600}],
        expected_costs=20000,
    )
    r = household.lamal(req)
    assert {o.deductible: o.co_payment for o in r.options} == {300: 700, 2500: 700}
    assert r.best_deductible == 300 and r.break_even_costs == 1633.33
    v = household.verify_lamal(household.LamalVerifyInput(request=req, computed=r))
    assert v.consistent, v
    with pytest.raises(ValueError, match="not allowed"):
        household.LamalRequest(
            options=[{"deductible": 400, "premium": 1}, {"deductible": 300, "premium": 2}]
        )


def test_pillar3a_years() -> None:
    r = household.pillar3a(household.Pillar3aRequest(year=2026, marginal_tax_rate=0.2))
    assert r.max_deduction == 7258 and r.tax_saving == 1451.6
    rich = household.pillar3a(
        household.Pillar3aRequest(
            year=2027, has_pension_fund=False, earned_income=500000, marginal_tax_rate=0.4
        )
    )
    assert rich.max_deduction == 36864
    with pytest.raises(ToolError, match="earned income"):
        household.pillar3a(
            household.Pillar3aRequest(year=2027, has_pension_fund=False, marginal_tax_rate=0.3)
        )


def test_car_with_interest() -> None:
    req = household.CarRequest(
        purchase_price=45000,
        resale_value=20000,
        years=6,
        km_per_year=12000,
        consumption_per_100km=17,
        energy_price=0.3,
        insurance_per_year=1100,
        maintenance_per_year=500,
        interest_rate=0.04,
    )
    r = household.car(req)
    # 25000/6 + 612 + 1600 + 32500 x 4 % = 7678.67 a year
    assert r.yearly_cost == 7678.67 and r.monthly_cost == 639.89
    assert household.verify_car(household.CarVerifyInput(request=req, computed=r)).consistent


def test_rent_or_buy_by_hand() -> None:
    req = household.RentBuyRequest(
        price=1_000_000,
        equity=200_000,
        monthly_rent=2800,
        years=10,
        mortgage_rate=0.015,
        return_on_equity=0.03,
        price_growth=0.01,
        rent_growth=0.01,
        purchase_costs=30_000,
    )
    r = household.rent_or_buy(req)
    # 800,000 x 1.5 % + 1 % maintenance + 200,000 x 3 % = 12,000 + 10,000 + 6,000
    assert r.owning_first_year == 28_000
    # 280,000 + 30,000 - 1,000,000 x (1.01^10 - 1) = 310,000 - 104,622.13
    assert r.value_change == 104_622.13 and r.owning_total == 205_377.87
    assert r.renting_first_year == 33_600 and r.renting_total == 351_530.34
    assert r.cheaper == "buy" and r.result == 146_152.47
    assert household.verify_rent_or_buy(
        household.RentBuyVerifyInput(request=req, computed=r)
    ).consistent


def test_rent_or_buy_rejects_equity_above_price() -> None:
    with pytest.raises(ValueError):
        household.RentBuyRequest(price=100, equity=200, monthly_rent=1, mortgage_rate=0.01)


@pytest.mark.parametrize(
    ("request_", "monthly", "birth"),
    [
        # GE: 311 (first child), 415 training (second), 411 (third, from the third child);
        # the newborn is the third child, so the higher birth amount 3,073.
        (
            {"canton": "GE", "children": [{"age": 10}, {"age": 17, "in_training": True},
                                          {"age": 0}], "births": 1},
            [311, 415, 411],
            3073,
        ),
        ({"canton": "ZH", "children": [{"age": 13}, {"age": 5}]}, [268, 215], None),
        # VD twins: 1,617 x 2 = 3,234 per child for a multiple birth.
        ({"canton": "VD", "children": [{"age": 0}, {"age": 0}], "births": 2}, [322, 322], 6468),
        ({"canton": "ZG", "children": [{"age": 19, "in_training": True}]}, [385], None),
        ({"canton": "BE", "children": [{"age": 18}, {"age": 16, "in_training": True}]},
         [0, 310], None),
        ({"canton": "SZ", "children": [{"age": 0}], "births": 1}, [230], 1000),
    ],
)  # fmt: skip
def test_family_allowances_from_the_ofas_table(
    request_: dict[str, object], monthly: list[int], birth: int | None
) -> None:
    req = family.FamilyRequest.model_validate(request_)
    r = family.allowances(req)
    assert [c.monthly for c in r.children] == monthly
    assert r.monthly_total == sum(monthly) and r.yearly_total == 12 * sum(monthly)
    assert (r.birth_allowance or None) == birth
    assert family.verify(family.FamilyVerifyInput(request=req, computed=r)).consistent


def test_family_allowances_refuse_an_unpinned_year() -> None:
    req = family.FamilyRequest(canton="BE", year=2027, children=[family.Child(age=1)])
    with pytest.raises(ToolError, match="not pinned yet"):
        family.allowances(req)


def test_every_canton_pays_at_least_the_federal_minimum() -> None:
    for canton, rates in family.RATES_2026.items():
        assert rates.child >= 215 and rates.training >= 268, canton
    assert len(family.RATES_2026) == 26


@pytest.mark.parametrize(
    ("fields", "daily", "days", "total"),
    [
        # 6,000 x 0.8 / 30 = 160 a day; 98 days = 15,680
        ({"parent": "mother", "monthly_salary": 6000}, 160, 98, 15680),
        # 9,000 x 0.8 / 30 = 240, capped at 220; 98 days = 21,560
        ({"parent": "mother", "monthly_salary": 9000}, 220, 98, 21560),
        # self-employed 72,000 x 0.8 / 360 = 160; 14 days = 2,240
        ({"parent": "other_parent", "yearly_income": 72000}, 160, 14, 2240),
    ],
)
def test_parental_leave_by_hand(
    fields: dict[str, object], daily: float, days: int, total: float
) -> None:
    req = family.LeaveRequest.model_validate(fields)
    r = family.parental_leave(req)
    assert (r.daily_allowance, r.days, r.total) == (daily, days, total)
    assert family.verify_leave(family.LeaveVerifyInput(request=req, computed=r)).consistent


def test_parental_leave_needs_one_income() -> None:
    with pytest.raises(ValueError):
        family.LeaveRequest(parent="mother")


# --------------------------------------------------------------------------- skills

MODELS = {
    "swiss-working-days": (workdays.CalculateInput, workdays.WorkdaysResult),
    "swiss-notice-period": (employment.NoticeRequest, employment.NoticeResult),
    "swiss-vacation-days": (employment.VacationRequest, employment.VacationResult),
    "swiss-mortgage-affordability": (household.MortgageRequest, household.MortgageResult),
    "swiss-lamal-deductible": (household.LamalRequest, household.LamalResult),
    "swiss-pillar-3a": (household.Pillar3aRequest, household.Pillar3aResult),
    "car-cost": (household.CarRequest, household.CarResult),
    "rent-or-buy": (household.RentBuyRequest, household.RentBuyResult),
    "swiss-family-allowances": (family.FamilyRequest, family.FamilyResult),
    "swiss-parental-leave": (family.LeaveRequest, family.LeaveResult),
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
    "w2-mo-01": {"price": 900000, "equity": 200000, "gross_income": 150000},
    "w2-mo-02": {"equity": 250000, "gross_income": 120000},
    "w2-la-01": {
        "options": [{"deductible": 300, "premium": 4800}, {"deductible": 2500, "premium": 3600}],
        "expected_costs": 2000,
    },
    "w2-la-02": {
        "options": [{"deductible": 300, "premium": 4800}, {"deductible": 2500, "premium": 3600}],
    },
    "w2-p3-01": {"year": 2027, "marginal_tax_rate": 0.3},
    "w2-p3-02": {
        "year": 2027,
        "has_pension_fund": False,
        "earned_income": 80000,
        "marginal_tax_rate": 0.25,
    },
    "w2-car-01": {
        "purchase_price": 40000,
        "resale_value": 16000,
        "years": 5,
        "km_per_year": 15000,
        "consumption_per_100km": 6.5,
        "energy_price": 1.85,
        "insurance_per_year": 1200,
        "tax_per_year": 400,
        "maintenance_per_year": 1000,
    },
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


# --------------------------------------------------------------------------- wave 2b

TASKS_B = {
    t["id"]: t
    for t in map(json.loads, (ROOT / "benchmarks" / "tasks-wave2b.jsonl").open(encoding="utf-8"))
}
INPUTS_B: dict[str, dict[str, object]] = {
    "w2b-fin-01": {"operation": "payment", "target_amount": 50000, "present_value": 5000,
                   "annual_rate": 0.02, "years": 5},
    "w2b-fin-02": {"operation": "payment", "purpose": "loan_repayment", "present_value": 30000,
                   "annual_rate": 0.05, "years": 4},
    "w2b-fin-03": {"operation": "payment", "target_amount": 12000, "annual_rate": 0, "years": 2},
    "w2b-rb-01": {"price": 1000000, "equity": 200000, "monthly_rent": 2800, "years": 10,
                  "mortgage_rate": 0.015, "return_on_equity": 0.03, "price_growth": 0.01,
                  "rent_growth": 0.01, "purchase_costs": 30000},
    "w2b-rb-02": {"price": 800000, "equity": 160000, "monthly_rent": 2000, "years": 10,
                  "mortgage_rate": 0.02},
    "w2b-fa-01": {"canton": "VD", "children": [{"age": 17, "in_training": True}, {"age": 9},
                                               {"age": 4}]},
    "w2b-fa-02": {"canton": "ZH", "children": [{"age": 13}, {"age": 5}]},
    "w2b-fa-03": {"canton": "TI", "children": [{"age": 3}]},
}  # fmt: skip


def test_every_wave2b_task_has_inputs() -> None:
    scored = {k for k, t in TASKS_B.items() if t["expected"]["value"] is not None}
    assert scored == set(INPUTS_B)


@pytest.mark.parametrize("task_id", sorted(INPUTS_B))
async def test_wave2b_task_agrees_with_the_skill(task_id: str) -> None:
    t = TASKS_B[task_id]
    result = await runtime().run_skill(t["peritus"]["skill"], INPUTS_B[task_id])
    assert result.status == "success", result.error
    got = resolve(result.data, t["peritus"]["path"])
    assert abs(got - t["expected"]["value"]) <= t["expected"]["abs_tol"], (got, t["expected"])


async def test_family_allowances_skill_refuses_2027() -> None:
    result = await runtime().run_skill(
        "swiss-family-allowances", {"canton": "GE", "year": 2027, "children": [{"age": 3}]}
    )
    assert result.status != "success"
