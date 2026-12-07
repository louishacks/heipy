"""Skills replayed from real recorded MCP replies (offline, reproducible).

The recordings under `recordings/` were made live with the pinned servers. Expected
values below are the BFS figures in those recordings.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.tools import ToolRegistry, data, finance, stats, swiss
from peritus.tools.gateway import McpGateway

ROOT = Path(__file__).resolve().parents[1]


def replay_runtime() -> Runtime:
    tools = ToolRegistry()
    for module in (finance, stats, data):
        module.register(tools)
    swiss.register(tools, McpGateway(mode="replay", recordings_dir=ROOT / "recordings"))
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
