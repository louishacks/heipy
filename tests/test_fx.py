"""Daily CHF rates from the ECB reference rates (recordings of 2026-12-09)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from heipy import Runtime, SkillRegistry
from heipy.errors import ToolError
from heipy.tools import default_registry, fx
from heipy.tools.gateway import DataGateway

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def gateway() -> DataGateway:
    return DataGateway(mode="replay", recordings_dir=ROOT / "recordings")


async def rate(gateway: DataGateway, **request) -> tuple[fx.CrossRateResult, fx.EcbObservations]:
    req = fx.DailyRateInput(**request)
    obs = await fx.make_daily_rates(lambda: gateway)(req)
    result = fx.cross_rate(fx.CrossRateInput(request=req, observations=obs))
    check = fx.verify(fx.CrossRateVerifyInput(request=req, observations=obs, computed=result))
    assert check.consistent, check
    return result, obs


async def test_usd_cross_rate_and_conversion(gateway: DataGateway) -> None:
    # 2026-12-08: CHF 0.9278 per EUR, USD 1.0846 per EUR
    result, obs = await rate(gateway, currency="USD", date="2026-12-08", amount=250)
    assert result.rate_date == "2026-12-08"
    assert result.chf_per_unit == 0.855431  # 0.9278 / 1.0846
    assert result.units_per_chf == 1.169  # 1.0846 / 0.9278 = 1.1690019
    assert result.converted == 213.86 and result.converted_currency == "CHF"
    assert obs.days[0] == "2026-11-30"
    assert obs.sources[0].institution == "European Central Bank (ECB)"
    assert obs.sources[0].dataset_id == "EXR.D.CHF+USD.EUR.SP00.A"


async def test_weekend_uses_the_last_earlier_rate(gateway: DataGateway) -> None:
    result, _ = await rate(gateway, currency="EUR", date="2026-12-06")
    assert (result.rate_date, result.chf_per_unit) == ("2026-12-04", 0.9223)
    assert result.currency_per_eur is None
    assert result.caveats[0].startswith("No ECB rate on 2026-12-06")


async def test_from_chf_and_small_units(gateway: DataGateway) -> None:
    gbp, _ = await rate(
        gateway, currency="GBP", date="2026-12-08", amount=1000, direction="from_chf"
    )
    assert (gbp.converted, gbp.converted_currency) == (899.87, "GBP")  # 1000 x 0.8349 / 0.9278
    jpy, _ = await rate(gateway, currency="JPY", date="2026-12-08", amount=10000)
    assert jpy.chf_per_unit == 0.00532453 and jpy.converted == 53.25


def test_verify_catches_a_wrong_rate() -> None:
    obs = fx.EcbObservations(
        currency="USD",
        days=["2026-12-08"],
        chf_per_eur=[0.9278],
        currency_per_eur=[1.0846],
        sources=[],
    )
    req = fx.DailyRateInput(currency="USD", date="2026-12-08", amount=100)
    good = fx.cross_rate(fx.CrossRateInput(request=req, observations=obs))
    bad = good.model_copy(update={"chf_per_unit": 0.8556, "converted": 85.56})
    check = fx.verify(fx.CrossRateVerifyInput(request=req, observations=obs, computed=bad))
    assert not check.consistent


async def test_refusals(gateway: DataGateway) -> None:
    daily = fx.make_daily_rates(lambda: gateway)
    tomorrow = dt.date.today() + dt.timedelta(days=1)
    with pytest.raises(ToolError, match="future"):
        await daily(fx.DailyRateInput(currency="USD", date=tomorrow))
    with pytest.raises(ToolError, match="1999"):
        await daily(fx.DailyRateInput(currency="USD", date="1998-12-31"))
    obs = fx.EcbObservations(
        currency="USD", days=["2026-12-08"], chf_per_eur=[0.9], currency_per_eur=[1.1], sources=[]
    )
    with pytest.raises(ToolError, match="not those"):
        fx.cross_rate(
            fx.CrossRateInput(
                request=fx.DailyRateInput(currency="GBP", date="2026-12-08"), observations=obs
            )
        )


@pytest.mark.parametrize(
    ("name", "model"),
    [
        ("input.json", fx.DailyRateInput),
        ("rates.json", fx.EcbObservations),
        ("output.json", fx.CrossRateResult),
    ],
)
def test_schemas_match_the_tool_models(name: str, model: type) -> None:
    on_disk = json.loads((ROOT / "skills/chf-daily-rate/schemas" / name).read_text())
    assert on_disk == model.model_json_schema()


@pytest.mark.parametrize(
    "example", sorted((ROOT / "skills/chf-daily-rate/examples").glob("*.json"))
)
async def test_skill_runs_without_a_model(example: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEIPY_MCP_MODE", "replay")
    monkeypatch.setenv("HEIPY_RECORDINGS_DIR", str(ROOT / "recordings"))
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    assert rt.validate_skill("chf-daily-rate") == []
    result = await rt.run_skill("chf-daily-rate", json.loads(example.read_text()))
    assert result.status == "success", result.error
    assert result.data["sources"][0]["institution"] == "European Central Bank (ECB)"
