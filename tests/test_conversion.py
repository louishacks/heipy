"""Unit conversion (`peritus.tools.conversion`): Pint against the catalog's exact factors."""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest

from peritus.errors import ToolError
from peritus.tools.conversion import (
    CATALOG,
    ConvertInput,
    ConvertResult,
    VerifyInput,
    convert,
    exact_convert,
    find_unit,
    registry,
    verify,
)

SKILL = Path(__file__).resolve().parents[1] / "skills" / "unit-converter"
PINT_BASE = {
    "length": "meter", "area": "meter**2", "volume": "meter**3", "mass": "kilogram",
    "time": "second", "speed": "meter/second", "energy": "joule", "power": "watt",
    "pressure": "pascal", "data": "byte", "fuel": "meter**3/meter",
    "electricity": "joule/meter",
}  # fmt: skip


def run(**payload: object) -> ConvertResult:
    request = ConvertInput.model_validate(payload)
    result = convert(request)
    checked = verify(VerifyInput(request=request, computed=result))
    assert checked.consistent, checked
    return result


@pytest.mark.parametrize("unit", [u for u in CATALOG if u.category != "temperature"],
                         ids=lambda u: u.key)  # fmt: skip
def test_pint_and_the_catalog_agree_on_every_unit(unit) -> None:  # type: ignore[no-untyped-def]
    base = PINT_BASE[unit.category]
    target = f"1/({base})" if unit.inverse else base
    size = registry().Quantity(Fraction(1), unit.pint).to(target).magnitude
    assert Fraction(size) == pytest.approx(unit.factor, rel=1e-12)


@pytest.mark.parametrize(
    ("value", "src", "dst", "expected"),
    [
        (100, "km/h", "m/s", Fraction(250, 9)),
        (6.5, "L/100km", "km/L", Fraction(200, 13)),
        # 100 km / 5 L = 20 km/L, times 3.785411784 L per US gallon, per 1.609344 km per mile
        (5, "L/100 km", "mpg", 20 * Fraction("3.785411784") / Fraction("1.609344")),
        (20, "°C", "°F", 68),
        (-40, "°F", "°C", -40),
        (0, "°C", "K", Fraction("273.15")),
        (1, "tasse", "ml", Fraction("236.5882365")),
        (2, "EL", "mL", 30),
        (3, "c. à café", "mL", 15),
        (150, "CV", "kW", Fraction("110.3248125")),
        (1, "acre", "m2", Fraction("4046.8564224")),
        (12, "Zoll", "cm", Fraction("30.48")),
        (1, "GiB", "MB", Fraction("1073.741824")),
        (18, "kWh/100 km", "km/kWh", Fraction(50, 9)),
        (100, "Kalorien", "J", Fraction("418.4")),
    ],
)
def test_conversions(value: float, src: str, dst: str, expected: Fraction) -> None:
    result = run(operation="convert", value=value, from_unit=src, to_unit=dst)
    assert result.magnitude == pytest.approx(float(expected), rel=1e-12)
    assert result.unit == find_unit(dst).key


def test_reciprocal_and_assumptions_are_stated() -> None:
    result = run(operation="convert", value=30, from_unit="mpg", to_unit="L/100km")
    assert result.steps[0].startswith("mpg_us and L/100km are reciprocal")
    assert result.assumptions == ["mpg = miles per US gallon."]
    assert result.exact == "112903/14400"


def test_units_are_never_guessed() -> None:
    assert find_unit("MW").key == "MW"
    with pytest.raises(ToolError, match="Unknown unit 'mW'"):
        find_unit("mW")  # milliwatt is not megawatt
    assert find_unit("LITRES").key == "L"  # words match in any case
    assert find_unit("l / 100 km").key == "L/100km"
    with pytest.raises(ToolError, match="Unknown unit"):
        find_unit("2*meter")  # never handed to Pint
    with pytest.raises(ToolError, match="Cannot convert mass"):
        run(operation="convert", value=1, from_unit="kg", to_unit="m")
    with pytest.raises(ToolError, match="negative"):
        run(operation="convert", value=-1, from_unit="kg", to_unit="g")


def test_energy_use() -> None:
    result = run(
        operation="energy_use", power={"value": 60, "unit": "W"}, hours_per_day=5,
        days=365, price_per_kwh=0.32,
    )  # fmt: skip
    assert result.kwh_per_day == pytest.approx(0.3)
    assert result.energy_kwh == pytest.approx(109.5)
    assert result.cost == pytest.approx(35.04)
    with pytest.raises(ToolError, match="not a unit of power"):
        run(operation="energy_use", power={"value": 2, "unit": "kWh"}, hours_per_day=1)


def test_recipe() -> None:
    result = run(
        operation="recipe",
        ingredients=[
            {"name": "flour", "value": 2, "unit": "cups"},
            {"name": "butter", "value": 4, "unit": "oz"},
            {"name": "eggs", "value": 2},
        ],
        servings=4,
        target_servings=2,
        metric=True,
    )
    flour, butter, eggs = result.ingredients
    assert (flour.scaled, flour.metric, flour.metric_unit) == (1, pytest.approx(236.5882365), "mL")
    assert (butter.scaled, butter.metric, butter.metric_unit) == (
        2,
        pytest.approx(56.69904625),
        "g",
    )
    assert (eggs.scaled, eggs.unit, eggs.metric) == (1, None, None)
    with pytest.raises(ToolError, match="not a quantity to scale"):
        run(operation="recipe", ingredients=[{"name": "oven", "value": 180, "unit": "°C"}],
            servings=4, target_servings=8)  # fmt: skip


def test_verify_catches_a_wrong_result() -> None:
    request = ConvertInput.model_validate(
        {"operation": "convert", "value": 10, "from_unit": "mi", "to_unit": "km"}
    )
    result = convert(request)
    wrong = result.model_copy(update={"magnitude": 16.0})  # 1.6 km per mile, rounded
    assert not verify(VerifyInput(request=request, computed=wrong)).consistent
    assert exact_convert(Fraction(10), find_unit("mi"), find_unit("km")) == Fraction("16.09344")


def test_schemas_are_up_to_date() -> None:
    for name, model in (("input.json", ConvertInput), ("output.json", ConvertResult)):
        assert json.loads((SKILL / "schemas" / name).read_text()) == model.model_json_schema()
    for example in (SKILL / "examples").glob("*.json"):
        run(**json.loads(example.read_text()))


def test_currencies_are_not_offered_to_the_unit_converter() -> None:
    from peritus import SkillRegistry
    from peritus.routing import offered

    skill = SkillRegistry.discover(SKILL.parent).get("unit-converter")
    assert not offered("Convertis 100 euros en francs suisses", skill)
    assert not offered("Wie viel sind 100 Dollar? Wechselkurs bitte", skill)
    assert offered("Heizlüfter 2 kW, 6 Stunden pro Tag, 0.30 Franken pro kWh", skill)
    assert offered("Combien de pieds font 3 mètres ?", skill)
