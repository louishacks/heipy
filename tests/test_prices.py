"""Purchasing power from the CPI (offline, synthetic index levels)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus.errors import ToolError
from peritus.tools import prices
from peritus.tools.swiss import Observation

ROOT = Path(__file__).resolve().parents[1]


def months(year: int, level: float) -> list[Observation]:
    return [Observation(period=f"{year}-{m:02d}", value=level) for m in range(1, 13)]


def request(**kw: object) -> prices.PurchasingPowerRequest:
    obs = months(2020, 100) + months(2021, 102) + months(2022, 105.06)
    return prices.PurchasingPowerRequest(
        **{"amount": 1000, "from_year": 2020, "to_year": 2022, "observations": obs, **kw}
    )


def test_equivalent_and_real_value() -> None:
    r = prices.purchasing_power(request())
    assert r.equivalent_amount == 1050.60
    assert r.real_value == 951.84
    assert r.cumulative_inflation == pytest.approx(0.0506)
    assert prices.verify(
        prices.PurchasingPowerVerifyInput(request=request(), computed=r)
    ).consistent


def test_verify_catches_a_wrong_amount() -> None:
    r = prices.purchasing_power(request()).model_copy(update={"equivalent_amount": 1060.0})
    v = prices.verify(prices.PurchasingPowerVerifyInput(request=request(), computed=r))
    assert not v.consistent


def test_incomplete_year_is_refused() -> None:
    obs = months(2020, 100) + months(2021, 102)[:11]
    with pytest.raises(ToolError, match="2021"):
        prices.purchasing_power(request(to_year=2021, observations=obs))


def test_years_must_be_ordered() -> None:
    with pytest.raises(ValueError, match="before"):
        prices.PurchasingPowerInput(amount=1, from_year=2025, to_year=2020)


def test_schemas_match_the_models() -> None:
    folder = ROOT / "skills" / "swiss-purchasing-power" / "schemas"
    for name, model in (
        ("input.json", prices.PurchasingPowerInput),
        ("output.json", prices.PurchasingPowerResult),
    ):
        assert json.loads((folder / name).read_text()) == model.model_json_schema(), name
