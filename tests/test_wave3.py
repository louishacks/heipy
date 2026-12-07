"""Wave 3 of the showcase skills (small companies): late interest, audit, depreciation,
break-even. Expected values are worked out by hand in the comments."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.errors import ToolError
from peritus.tools import business, default_registry

ROOT = Path(__file__).resolve().parents[1]
SKILLS = SkillRegistry.discover(ROOT / "skills")


def runtime() -> Runtime:
    return Runtime(SKILLS, default_registry(), None, retry_delay_s=0)


# --------------------------------------------------------------------------- late interest


@pytest.mark.parametrize(
    ("fields", "days", "interest"),
    [
        # 1 March to 31 August 2026: 31+30+31+30+31+31 = 184 days; 12,000 x 5 % x 184 / 365
        ({"amount": 12000, "start": "2026-03-01", "end": "2026-08-31"}, 184, 302.47),
        # 30/360: 6 months of 30 days = 180 days; 12,000 x 5 % / 2 = 300
        ({"amount": 12000, "start": "2026-03-01", "end": "2026-08-31", "day_count": "30/360"},
         180, 300.0),
        # a whole leap-free year at 8 % agreed: 365 days, 1,000 x 8 % = 80
        ({"amount": 1000, "start": "2026-01-01", "end": "2026-12-31", "rate": 0.08}, 365, 80.0),
    ],
)  # fmt: skip
def test_late_interest_by_hand(fields: dict[str, object], days: int, interest: float) -> None:
    req = business.InterestRequest.model_validate(fields)
    r = business.late_interest(req)
    assert (r.days, r.interest) == (days, interest)
    assert r.total == round(float(str(fields["amount"])) + interest, 2)
    assert business.verify_interest(
        business.InterestVerifyInput(request=req, computed=r)
    ).consistent


def test_late_interest_refuses_end_before_start() -> None:
    with pytest.raises(ValueError):
        business.InterestRequest(amount=1, start="2026-02-01", end="2026-01-01")


# --------------------------------------------------------------------------- audit


def year(balance: float, revenue: float, jobs: float) -> business.YearFigures:
    return business.YearFigures(balance_sheet_total=balance, revenue=revenue, full_time_jobs=jobs)


@pytest.mark.parametrize(
    ("previous", "last", "audit"),
    [
        (year(25e6, 45e6, 100), year(22e6, 30e6, 260), "ordinary"),  # two and two
        (year(25e6, 45e6, 100), year(10e6, 30e6, 100), "limited"),  # only one year
        (year(3e6, 5e6, 8), year(3.2e6, 5.5e6, 9), "limited, opting out possible"),
        (year(20e6, 40e6, 250), year(20e6, 40e6, 250), "limited"),  # equal is not above
    ],
)
def test_audit_thresholds(
    previous: business.YearFigures, last: business.YearFigures, audit: str
) -> None:
    req = business.AuditRequest(previous_year=previous, last_year=last)
    r = business.audit(req)
    assert r.audit == audit
    assert business.verify_audit(business.AuditVerifyInput(request=req, computed=r)).consistent


def test_listed_company_is_always_audited_ordinarily() -> None:
    req = business.AuditRequest(
        previous_year=year(1, 1, 1), last_year=year(1, 1, 1), listed_or_bonds=True
    )
    assert business.audit(req).audit == "ordinary"


# --------------------------------------------------------------------------- depreciation


def test_vehicle_declining_40_percent() -> None:
    # 50,000 x 40 % = 20,000; 30,000 x 40 % = 12,000; 18,000 x 40 % = 7,200 -> 10,800
    req = business.DepreciationRequest(cost=50000, category="motor_vehicles", years=3)
    r = business.depreciation(req)
    assert [y.depreciation for y in r.schedule] == [20000, 12000, 7200]
    assert r.book_value_end == 10800 and r.rate == 0.4
    assert business.verify_depreciation(
        business.DepreciationVerifyInput(request=req, computed=r)
    ).consistent


def test_straight_line_is_half_the_rate_and_stops_at_zero() -> None:
    # IT 40 % -> 20 % of 10,000 = 2,000 a year, written off after 5 years
    req = business.DepreciationRequest(
        cost=10000, category="it_hardware_software", method="straight_line", years=6
    )
    r = business.depreciation(req)
    assert [y.depreciation for y in r.schedule] == [2000] * 5 + [0]
    assert r.book_value_end == 0


def test_residential_building_with_land_is_one_and_a_half_percent() -> None:
    r = business.depreciation(
        business.DepreciationRequest(cost=1_000_000, category="residential_building_with_land",
                                     years=1)
    )  # fmt: skip
    assert r.result == 15000


def test_depreciation_needs_one_rate() -> None:
    with pytest.raises(ValueError):
        business.DepreciationRequest(cost=1, years=1)
    with pytest.raises(ValueError):
        business.DepreciationRequest(cost=1, years=1, rate=0.1, category="motor_vehicles")


# --------------------------------------------------------------------------- break-even


def test_break_even_by_hand() -> None:
    # margin 80 - 50 = 30; 120,000 / 30 = 4,000 units = CHF 320,000;
    # at 5,000 units: profit 5,000 x 30 - 120,000 = 30,000, safety margin 1,000 / 5,000
    req = business.BreakEvenRequest(
        fixed_costs=120000, price=80, variable_cost=50, expected_units=5000
    )
    r = business.break_even(req)
    assert (r.break_even_units, r.break_even_revenue) == (4000, 320000)
    assert (r.profit_at_expected, r.safety_margin) == (30000, 0.2)
    assert business.verify_break_even(
        business.BreakEvenVerifyInput(request=req, computed=r)
    ).consistent


def test_break_even_rounds_units_up_and_refuses_no_margin() -> None:
    r = business.break_even(business.BreakEvenRequest(fixed_costs=100, price=7, variable_cost=4))
    assert r.break_even_units_rounded_up == 34  # 100 / 3 = 33.3
    with pytest.raises(ToolError):
        business.break_even(business.BreakEvenRequest(fixed_costs=1, price=5, variable_cost=5))


# --------------------------------------------------------------------------- skills

MODELS = {
    "swiss-late-interest": (business.InterestRequest, business.InterestResult),
    "swiss-audit-requirement": (business.AuditRequest, business.AuditResult),
    "swiss-depreciation": (business.DepreciationRequest, business.DepreciationResult),
    "break-even": (business.BreakEvenRequest, business.BreakEvenResult),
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
