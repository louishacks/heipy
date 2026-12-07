"""Wave 1 of the showcase skills: rent adjustment, pension estimate, payroll 2027."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.bench import resolve
from peritus.errors import ToolError
from peritus.tools import default_registry, pension, rent

ROOT = Path(__file__).resolve().parents[1]
D = dt.date


# --------------------------------------------------------------------------- rent


def adjust(**request) -> tuple[rent.RentResult, rent.RentLetter]:
    req = rent.RentRequest(**request)
    rates = rent.reference_rates(rent.RatesInput(**req.model_dump()))
    result = rent.adjust(rent.AdjustInput(request=req, rates=rates))
    check = rent.verify(rent.VerifyInput(request=req, rates=rates, computed=result))
    assert check.consistent, check
    return result, rent.letter(rent.LetterInput(request=req, computed=result))


def test_reference_rate_table() -> None:
    at = lambda day: rent._rate_at(day)[0]  # noqa: E731
    assert at(D(2008, 9, 10)) == rent.Decimal("0.035")
    assert at(D(2023, 12, 1)) == rent.Decimal("0.015")
    assert at(D(2023, 12, 2)) == rent.Decimal("0.0175")
    assert at(D(2025, 9, 1)) == rent.Decimal("0.015")
    assert at(D(2026, 12, 7)) == rent.Decimal("0.0125")
    with pytest.raises(ToolError, match="lease"):
        at(D(2005, 1, 1))


@pytest.mark.parametrize(
    ("steps", "percent"), [(-1, -2.91), (-2, -5.66), (-3, -8.26), (-4, -10.71), (1, 3), (2, 6)]
)
def test_rate_effect_matches_the_published_rates(steps: int, percent: float) -> None:
    assert round(float(rent.rate_effect(steps)) * 100, 2) == percent


def test_rent_reduction_and_letter() -> None:
    r, letter = adjust(net_rent=1850, basis_rate=0.0175, date="2026-12-07")
    assert (r.quarter_points, r.new_rent, r.change_amount) == (-2, 1745.28, -104.72)
    assert r.direction == "reduction" and r.current_since == D(2025, 9, 2)
    assert letter.applicable and "5,66 %" in letter.text and "CHF 1’745.28" in letter.text
    assert "[Votre nom]" in letter.blanks


@pytest.mark.parametrize("language", ["fr", "de", "it", "en"])
def test_rent_letter_renders_as_pdf(language: str) -> None:
    from peritus import letters

    _, out = adjust(
        net_rent=1850,
        basis_rate=0.0175,
        date="2026-12-07",
        language=language,
        cpi_basis=100,
        cpi_current=100.5,
    )
    assert out.letter is not None
    checked = letters.check(out.letter)
    assert checked.unknown_citations == [] and checked.unsupported_characters == []
    assert [c.article for c in checked.citations] == ["270a"]
    assert letters.render_pdf(out.letter).startswith(b"%PDF")


def test_rent_increase_has_no_letter() -> None:
    r, letter = adjust(net_rent=1500, basis_rate=0.0125, date="2024-01-15", language="en")
    assert r.change_amount == 90 and r.direction == "increase"
    assert not letter.applicable and letter.text is None


def test_rent_with_inflation_and_costs() -> None:
    r, letter = adjust(
        net_rent=2000,
        basis_date="2023-07-01",
        date="2026-07-01",
        cpi_basis=100,
        cpi_current=102,
        general_cost_rate=0.005,
        language="de",
        tenant_name="Anna Muster",
    )
    # -2.91 % + 40 % x 2 % + 0.5 % x 36/12 = -0.6126 %
    assert r.basis_rate == 0.015 and len(r.components) == 3
    assert r.new_rent == 1987.75
    assert "Anna Muster" in letter.text and "[Ihr Name]" not in letter.text
    assert "Teuerung" in letter.text and "0,50 %" in letter.text


def test_rent_basis_rate_wins_over_the_date() -> None:
    r, _ = adjust(net_rent=1000, basis_rate=0.02, basis_date="2024-01-01", date="2026-12-01")
    assert r.basis_rate == 0.02 and any("differs" in a for a in r.assumptions)


def test_rent_request_needs_a_basis() -> None:
    with pytest.raises(ValueError, match="basis_rate or basis_date"):
        rent.RentRequest(net_rent=1000)
    with pytest.raises(ValueError, match="cpi"):
        rent.RentRequest(net_rent=1000, basis_rate=0.015, cpi_basis=100)


# --------------------------------------------------------------------------- pension


def estimate(**request) -> pension.PensionResult:
    req = pension.PensionRequest(**request)
    params = pension.parameters(pension.ParametersInput(year=req.year))
    result = pension.calculate(pension.CalculateInput(request=req, parameters=params))
    check = pension.verify(pension.VerifyInput(request=req, parameters=params, computed=result))
    assert check.consistent, check
    return result


@pytest.mark.parametrize(
    ("income", "monthly"),
    [(10000, 1280), (15360, 1280), (46080, 1945.6), (60000, 2131.2), (92160, 2560), (200000, 2560)],
)
def test_ahv_formula_2027(income: float, monthly: float) -> None:
    # 2027: minimum 1280; 36 x 1280 = 46080 (both branches give 1945.60), 72 x = 92160
    assert estimate(average_income=income, year=2027).ahv_monthly == monthly


def test_ahv_partial_and_thirteenth() -> None:
    r = estimate(average_income=75000, contribution_years=33, year=2027)
    assert r.ahv_monthly == 1748.4 and r.ahv_annual_with_13th == 22729.2
    assert any("33/44" in a for a in r.assumptions)


@pytest.mark.parametrize(
    ("birth", "sex", "age"),
    [
        (1960, "female", 64),
        (1961, "female", 64.25),
        (1962, "female", 64.5),
        (1963, "female", 64.75),
        (1964, "female", 65),
        (1955, "male", 65),
        (1970, None, 65),
    ],
)
def test_reference_age(birth: int, sex: str | None, age: float) -> None:
    assert estimate(birth_year=birth, sex=sex, year=2026).reference_age_years == age


def test_bvg_projection() -> None:
    r = estimate(age=55, annual_salary=80000, bvg_capital=200000, year=2027)
    assert r.bvg_years == 10 and r.bvg_capital_at_retirement == 348495.74
    assert r.bvg_annual_pension == 23697.71 and r.ahv_monthly is None
    young = estimate(age=30, annual_salary=60000, year=2026, retirement_age=65)
    assert young.bvg_years == 35 and young.bvg_capital_at_retirement > 0


def test_bvg_needs_an_age() -> None:
    with pytest.raises(ToolError, match="age"):
        estimate(annual_salary=80000, year=2027)


def test_pension_years_are_pinned() -> None:
    with pytest.raises(ToolError, match="2028"):
        pension.parameters(pension.ParametersInput(year=2028))
    assert pension.parameters(pension.ParametersInput(year=2027)).bvg_interest_rate == 0.02


# --------------------------------------------------------------------------- skills


@pytest.mark.parametrize(
    ("skill", "name", "model"),
    [
        ("swiss-rent-adjustment", "input.json", rent.RentRequest),
        ("swiss-rent-adjustment", "output.json", rent.RentResult),
        ("swiss-pension-estimate", "input.json", pension.PensionRequest),
        ("swiss-pension-estimate", "output.json", pension.PensionResult),
    ],
)
def test_schemas_match_the_tool_models(skill: str, name: str, model: type) -> None:
    on_disk = json.loads((ROOT / "skills" / skill / "schemas" / name).read_text())
    assert on_disk == model.model_json_schema()


EXAMPLES = sorted(
    p
    for s in ("swiss-rent-adjustment", "swiss-pension-estimate")
    for p in (ROOT / "skills" / s / "examples").glob("*.json")
)


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda p: f"{p.parent.parent.name}/{p.stem}")
async def test_skill_runs_without_a_model(example: Path) -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    result = await rt.run_skill(example.parent.parent.name, json.loads(example.read_text()))
    assert result.status == "success", result.error


# --------------------------------------------------------------------------- benchmark

TASKS = {
    t["id"]: t
    for t in map(json.loads, (ROOT / "benchmarks" / "tasks-wave1.jsonl").open(encoding="utf-8"))
}
INPUTS = {
    "w1-rent-01": {"net_rent": 1850, "basis_rate": 0.0175, "date": "2026-12-01"},
    "w1-rent-02": {"net_rent": 2400, "basis_date": "2024-01-31", "date": "2026-12-31"},
    "w1-rent-03": {
        "net_rent": 1600,
        "basis_rate": 0.015,
        "date": "2026-12-31",
        "cpi_basis": 104.0,
        "cpi_current": 107.1,
    },
    "w1-rent-04": {"net_rent": 1500, "basis_rate": 0.0125, "date": "2024-01-31"},
    "w1-rent-05": {"net_rent": 1300, "basis_rate": 0.02, "date": "2026-12-31", "language": "it"},
    "w1-pen-01": {"average_income": 60000, "year": 2027},
    "w1-pen-02": {"average_income": 40000, "year": 2026},
    "w1-pen-03": {"average_income": 110000, "year": 2027},
    "w1-pen-04": {"age": 55, "annual_salary": 80000, "bvg_capital": 200000, "year": 2027},
    "w1-pen-05": {"birth_year": 1962, "sex": "female"},
    "w1-pen-06": {"average_income": 75000, "contribution_years": 33, "year": 2027},
    "w1-pay-01": {"gross_salary": 7000, "age": 40, "year": 2027},
    "w1-pay-02": {"gross_salary": 9500, "salaries_per_year": 13, "age": 50, "year": 2027},
    "w1-pay-03": {"gross_salary": 60000, "period": "year", "year": 2027},
}


def test_every_task_has_inputs() -> None:
    scored = {k for k, t in TASKS.items() if t["expected"]["value"] is not None}
    assert scored == set(INPUTS)


@pytest.mark.parametrize("task_id", sorted(INPUTS))
async def test_task_agrees_with_the_skill(task_id: str) -> None:
    t = TASKS[task_id]
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    result = await rt.run_skill(t["peritus"]["skill"], INPUTS[task_id])
    assert result.status == "success", result.error
    got = resolve(result.data, t["peritus"]["path"])
    assert abs(got - t["expected"]["value"]) <= t["expected"]["abs_tol"], (got, t["expected"])


@pytest.mark.parametrize(
    ("query", "skill"),
    [
        (
            "If I save 200 CHF per month for 10 years at 4% per year, how much?",
            "financial-calculator",
        ),
        ("Mon loyer peut-il baisser avec le taux de référence ?", "swiss-rent-adjustment"),
        ("Combien toucherai-je de rente AVS à la retraite ?", "swiss-pension-estimate"),
    ],
)
def test_shortlist_ignores_function_words(query: str, skill: str) -> None:
    from peritus.routing import shortlist

    skills = SkillRegistry.discover(ROOT / "skills").list()
    assert skill in [s.name for s in shortlist(query, skills, 5)]
