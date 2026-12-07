"""Swiss data tools and the swiss-demographics skill, against a fake MCP server.

The numbers below are synthetic test values, not BFS data. Real recorded replies live
under `recordings/` and are tested in test_recordings.py.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from peritus import Runtime, SkillRegistry
from peritus.errors import ToolError
from peritus.tools import ToolRegistry, data, finance, stats, swiss
from peritus.tools.gateway import SERVERS, McpGateway
from peritus.tools.stats import SeriesInput, series_change

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "swiss-demographics"
NOW = datetime(2026, 12, 7, tzinfo=UTC)
SYNTHETIC = {"2020": 1000.0, "2021": 1010.0, "2022": None, "2023": 1050.0, "2024": 1102.5}


def fake_bfs() -> MCPServer:
    server = MCPServer("fake-bfs")

    @server.tool()
    def bfs_population(params: dict) -> dict:
        if params["region"] == "Jura":
            return {"error": "Region 'Jura' nicht gefunden.", "hint": "Verwende 'Schweiz'."}
        return {
            "table_id": "px-x-0102010000_101",
            "title": "Synthetic population table",
            "updated": "2026-01-01",
            "note": "Ständige Wohnbevölkerung.",
            "truncated": False,
            "rows": [
                {
                    "Kanton (-) / Bezirk (>>) / Gemeinde (......)": params["region"],
                    "Jahr": y,
                    "Wert": v,
                }
                for y, v in SYNTHETIC.items()
            ],
        }

    return server


def runtime(tmp_path: Path, mode: str = "record") -> Runtime:
    server = fake_bfs()
    gateway = McpGateway(
        mode=mode,
        recordings_dir=tmp_path,
        servers=SERVERS,
        connect=lambda spec: Client(server),
        now=lambda: NOW,
    )
    tools = ToolRegistry()
    for module in (finance, stats, data):
        module.register(tools)
    swiss.register(tools, gateway)
    return Runtime(SkillRegistry.discover(ROOT / "skills"), tools, None, retry_delay_s=0)


async def test_population_change_with_source(tmp_path: Path) -> None:
    rt = runtime(tmp_path)
    assert rt.validate_skill("swiss-demographics") == []
    result = await rt.run_skill(
        "swiss-demographics", {"region": "Genève", "start_year": 2020, "end_year": 2024}
    )
    assert result.status == "success", result.error
    assert result.data["start_value"] == 1000.0 and result.data["end_value"] == 1102.5
    assert result.data["percent_change"] == pytest.approx(0.1025)
    assert result.data["cagr"] == pytest.approx(0.0247, abs=1e-4)
    # 2022 is missing in the source: reported, never filled in.
    assert "gaps: 4 of 5 years" in result.data["caveats"][0]
    assert result.outputs["population"].kind.value == "retrieved"
    assert result.outputs["change"].kind.value == "computed"
    [source] = result.sources
    assert source.dataset_id == "px-x-0102010000_101"
    assert source.retrieved_at == NOW and source.period == "2020-2024"
    assert "BFS" in source.institution and source.licence


async def test_replay_gives_the_same_result(tmp_path: Path) -> None:
    inputs = {"region": "Schweiz", "start_year": 2021}
    recorded = await runtime(tmp_path, "record").run_skill("swiss-demographics", inputs)
    replayed = await runtime(tmp_path, "replay").run_skill("swiss-demographics", inputs)
    assert replayed.status == "success"
    assert replayed.data == recorded.data


async def test_years_outside_the_data_fail_clearly(tmp_path: Path) -> None:
    result = await runtime(tmp_path).run_skill(
        "swiss-demographics", {"region": "Schweiz", "start_year": 2010, "end_year": 2024}
    )
    assert result.status == "failed"
    assert "covers 2020-2024" in result.error


async def test_server_errors_are_reported(tmp_path: Path) -> None:
    result = await runtime(tmp_path).run_skill("swiss-demographics", {"region": "Jura"})
    assert result.status == "failed"
    assert "nicht gefunden" in result.error


def test_unknown_region_is_rejected_before_any_call() -> None:
    with pytest.raises(ValueError):
        swiss.PopulationInput(region="Atlantis")


def test_series_change_rules() -> None:
    one = series_change(SeriesInput(series=[{"period": 2024, "value": 5}]))
    assert one.change is None and "single year" in one.caveats[0]
    with pytest.raises(ToolError, match="increasing"):
        series_change(
            SeriesInput(series=[{"period": 2024, "value": 5}, {"period": 2023, "value": 4}])
        )


@pytest.mark.parametrize(
    ("name", "model"),
    [
        ("input.json", swiss.PopulationInput),
        ("population.json", swiss.PopulationSeries),
        ("change.json", stats.SeriesChange),
    ],
)
def test_schemas_match_the_tool_models(name: str, model: type) -> None:
    assert json.loads((SKILL / "schemas" / name).read_text()) == model.model_json_schema()
