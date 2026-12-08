"""Skills replayed from real recorded MCP replies (offline, reproducible).

The recordings under `recordings/` were made live with the pinned servers. Expected
values below are the BFS figures in those recordings.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.tools import ToolRegistry, data, finance, prices, stats, swiss
from peritus.tools.gateway import DataGateway

ROOT = Path(__file__).resolve().parents[1]


def replay_runtime() -> Runtime:
    tools = ToolRegistry()
    for module in (finance, stats, data, prices):
        module.register(tools)
    swiss.register(tools, DataGateway(mode="replay", recordings_dir=ROOT / "recordings"))
    return Runtime(SkillRegistry.discover(ROOT / "skills"), tools, None)


@pytest.mark.parametrize(
    ("inputs", "start", "end"),
    [
        ({"region": "Schweiz", "start_year": 2014, "end_year": 2024}, 8_237_666, 9_051_029),
        ({"region": "Genève", "start_year": 2020, "end_year": 2025}, 506_343, 537_084),
        ({"region": "Schweiz", "start_year": 2010}, 7_870_134, 9_127_125),
    ],
)
async def test_swiss_demographics_replay(inputs: dict, start: int, end: int) -> None:
    result = await replay_runtime().run_skill("swiss-demographics", inputs)
    assert result.status == "success", result.error
    assert (result.data["start_value"], result.data["end_value"]) == (start, end)
    assert result.data["caveats"] == []
    [source] = result.sources
    assert source.dataset_id == "px-x-0102010000_101"
    assert source.retrieved_at.date().isoformat() == "2026-12-07"


async def test_known_growth_figures() -> None:
    result = await replay_runtime().run_skill(
        "swiss-demographics", {"region": "Schweiz", "start_year": 2014, "end_year": 2024}
    )
    assert result.data["change"] == 813_363
    assert result.data["percent_change"] == pytest.approx(0.0987370695)
    assert result.data["cagr"] == pytest.approx(0.0094606115)


async def test_swiss_inflation_replay() -> None:
    """Expected values: the live run of 2026-12-07. Rounded to one decimal, 2020-2024 match
    the annual inflation published by the BFS (-0.7, 0.6, 2.8, 2.1, 1.1 %)."""
    result = await replay_runtime().run_skill(
        "swiss-economic-indicators",
        {"indicator": "inflation", "start_year": 2020, "end_year": 2025},
    )
    assert result.status == "success", result.error
    changes = {y["year"]: y["change"] for y in result.data["years"]}
    assert changes == pytest.approx(
        {
            2020: -0.0072586521,
            2021: 0.0058181439,
            2022: 0.0283502067,
            2023: 0.0213540333,
            2024: 0.0106232153,
            2025: 0.0015439923,
        }
    )
    assert {y: round(c * 100, 1) for y, c in changes.items()} == {
        2020: -0.7,
        2021: 0.6,
        2022: 2.8,
        2023: 2.1,
        2024: 1.1,
        2025: 0.2,
    }
    [source] = result.sources
    assert source.dataset_id == "plkopr" and "Dezember 2025 = 100" in source.title
    assert "BFS" in source.institution


async def test_eur_chf_replay() -> None:
    result = await replay_runtime().run_skill(
        "chf-exchange-rates", {"currency": "EUR", "start_year": 2015, "end_year": 2025}
    )
    assert result.status == "success", result.error
    assert (result.data["start_value"], result.data["end_value"]) == (1.06811, 0.93703)
    assert result.data["percent_change"] == pytest.approx(-0.1227214425)
    assert result.data["unit"] == "CHF per 1 EUR"


async def test_unemployment_replay() -> None:
    """Rounded, the 2023 and 2024 means match the SECO annual rates (2.0 and 2.4 %)."""
    result = await replay_runtime().run_skill(
        "swiss-economic-indicators",
        {"indicator": "unemployment", "start_year": 2023, "end_year": 2025},
    )
    assert result.status == "success", result.error
    values = {y["year"]: y["value"] for y in result.data["years"]}
    assert values == pytest.approx({2023: 1.9828826294, 2024: 2.3862365139, 2025: 2.83458553})
    assert result.sources[0].dataset_id == "amarbma"


@pytest.mark.parametrize(
    ("indicator", "expected"),
    [
        ("gdp_real", {2023: 0.0105282872, 2024: 0.0150956715, 2025: 0.016156662}),
        ("gdp_nominal", {2023: 0.021810842, 2024: 0.0283540984, 2025: 0.0240474574}),
    ],
)
async def test_gdp_replay(indicator: str, expected: dict) -> None:
    result = await replay_runtime().run_skill(
        "swiss-economic-indicators", {"indicator": indicator, "start_year": 2023, "end_year": 2025}
    )
    assert result.status == "success", result.error
    assert {y["year"]: y["change"] for y in result.data["years"]} == pytest.approx(expected)


async def test_purchasing_power_replay() -> None:
    result = await replay_runtime().run_skill(
        "swiss-purchasing-power", {"amount": 1000, "from_year": 2020, "to_year": 2025}
    )
    """Chained BFS annual rates 2021-2025 (0.6, 2.8, 2.1, 1.1, 0.2 %) give about 6.9 %."""
    assert result.status == "success", result.error
    assert result.data["equivalent_amount"] == 1069.29
    assert result.data["real_value"] == 935.2
    assert result.data["cumulative_inflation"] == pytest.approx(0.069291)
    assert {s.dataset_id for s in result.sources} == {"plkopr"}
