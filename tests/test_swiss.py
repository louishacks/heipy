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
from peritus.tools.gateway import SERVERS, DataGateway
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
    gateway = DataGateway(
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


# --------------------------------------------------------------------------- SNB


def _markdown(data: dict, truncated: bool = False) -> str:
    """The shape of swiss-snb-mcp 0.5.0 replies: Markdown with one JSON block."""
    body = json.dumps(data, ensure_ascii=False, indent=2)
    tail = "\n... (truncated, use a narrower date range)" if truncated else ""
    return f"## SNB Cube\n\n**Quelle:** data.snb.ch\n\n```json\n{body}{tail}\n```"


def _months(start: str, end: str) -> list[str]:
    y, m = int(start[:4]), int(start[5:])
    out = []
    while f"{y:04d}-{m:02d}" <= end:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def fake_snb(calls: list[dict]) -> MCPServer:
    server = MCPServer("fake-snb")

    @server.tool()
    def snb_get_cube_data(params: dict) -> str:
        assert "lang" not in params  # rejected by the real server in strict mode
        calls.append(params)
        if params["from_date"] < "2015":
            return "Error: SNB API returned HTTP 404."
        months = [p for p in _months(params["from_date"], params["to_date"]) if p <= "2026-01"]
        level = {
            "header": [{"dim": "Übersicht", "dimItem": "Landesindex – Synthetisch = 100"}],
            "metadata": {"key": "EPB@SNB.plkopr{LD2010100}", "frequency": "P1M", "scale": ""},
            # Synthetic: flat within a year, +1 % each year from 2018.
            "values": [{"date": p, "value": 100 * 1.01 ** (int(p[:4]) - 2018)} for p in months],
        }
        change = {
            "header": [{"dim": "Übersicht", "dimItem": "Veränderung ggü. Vorjahresmonat in %"}],
            "metadata": {"key": "EPB@SNB.plkopr{VVP}", "frequency": "P1M", "scale": ""},
            "values": [{"date": p, "value": 1.0} for p in months],
        }
        return _markdown({"timeseries": [level, change]}, truncated=params["from_date"] < "2016")

    @server.tool()
    def snb_get_annual_exchange_rates(params: dict) -> str:
        assert "lang" not in params
        values = [{"date": str(y), "value": 1.2 - 0.02 * (y - 2015)} for y in range(2015, 2026)]
        return _markdown(
            {
                "timeseries": [
                    {
                        "currency": "Euro (EUR)",
                        "unit": "CHF",
                        "key": "devkua.EUR1",
                        "values": values,
                    }
                ]
            }
        )

    return server


def snb_runtime(tmp_path: Path, calls: list[dict], http=None) -> Runtime:
    server = fake_snb(calls)
    gateway = DataGateway(
        mode="record",
        recordings_dir=tmp_path,
        servers=SERVERS,
        connect=lambda spec: Client(server),
        http_transport=http,
        now=lambda: NOW,
    )
    tools = ToolRegistry()
    for module in (finance, stats, data):
        module.register(tools)
    swiss.register(tools, gateway)
    return Runtime(SkillRegistry.discover(ROOT / "skills"), tools, None, retry_delay_s=0)


async def test_annual_inflation_from_monthly_cpi(tmp_path: Path) -> None:
    calls: list[dict] = []
    rt = snb_runtime(tmp_path, calls)
    assert rt.validate_skill("swiss-economic-indicators") == []
    result = await rt.run_skill("swiss-economic-indicators", {"start_year": 2019, "end_year": 2026})
    assert result.status == "success", result.error
    # Two-year windows from the year before start_year, so no reply is truncated.
    assert [(c["from_date"], c["to_date"]) for c in calls] == [
        ("2018-01", "2019-12"),
        ("2020-01", "2021-12"),
        ("2022-01", "2023-12"),
        ("2024-01", "2025-12"),
        ("2026-01", "2026-12"),
    ]
    years = result.data["years"]
    assert [y["year"] for y in years] == list(range(2019, 2026))  # 2026 is incomplete
    assert all(y["change"] == pytest.approx(0.01) for y in years)
    assert "Incomplete years left out: 2026." in result.data["caveats"]
    [source] = result.sources
    assert source.dataset_id == "plkopr" and source.period == "2018-01 to 2026-01"


async def test_truncated_and_error_replies_fail_clearly(tmp_path: Path) -> None:
    rt = snb_runtime(tmp_path, [])
    truncated = await rt.run_skill(
        "swiss-economic-indicators", {"start_year": 2016, "end_year": 2017}
    )
    assert truncated.status == "failed" and "truncated" in truncated.error
    error = await rt.run_skill("swiss-economic-indicators", {"start_year": 2010, "end_year": 2011})
    assert error.status == "failed" and "HTTP 404" in error.error


async def test_exchange_rate_change(tmp_path: Path) -> None:
    rt = snb_runtime(tmp_path, [])
    assert rt.validate_skill("chf-exchange-rates") == []
    result = await rt.run_skill(
        "chf-exchange-rates", {"currency": "EUR", "start_year": 2015, "end_year": 2025}
    )
    assert result.status == "success", result.error
    assert result.data["start_value"] == pytest.approx(1.2)
    assert result.data["end_value"] == pytest.approx(1.0)
    assert result.data["unit"] == "CHF per 1 EUR"
    assert result.sources[0].dataset_id == "devkua"


def test_annual_average_change_needs_complete_years() -> None:
    from peritus.tools.stats import AnnualAggregateInput, annual_aggregate

    obs = [{"period": f"2024-{m:02d}", "value": 100} for m in range(1, 12)]
    obs += [{"period": "2025-01", "value": 101}]
    with pytest.raises(ToolError, match="No complete year"):
        annual_aggregate(AnnualAggregateInput(observations=obs))
    quarters = [
        {"period": f"{y}-Q{q}", "value": 10.0 * (y - 2022)}
        for y in (2023, 2024)
        for q in range(1, 5)
    ]
    result = annual_aggregate(AnnualAggregateInput(observations=quarters, aggregation="sum"))
    assert [(y.year, y.value, y.change) for y in result.years] == [(2024, 80.0, 1.0)]


@pytest.mark.parametrize(
    ("skill", "name", "model"),
    [
        ("swiss-economic-indicators", "input.json", swiss.IndicatorInput),
        ("swiss-economic-indicators", "series.json", swiss.IndicatorSeries),
        ("swiss-economic-indicators", "output.json", stats.AnnualAggregate),
        ("chf-exchange-rates", "input.json", swiss.ExchangeRateInput),
        ("chf-exchange-rates", "rates.json", swiss.AnnualSeries),
        ("chf-exchange-rates", "output.json", stats.SeriesChange),
    ],
)
def test_snb_skill_schemas_match(skill: str, name: str, model: type) -> None:
    on_disk = json.loads((ROOT / "skills" / skill / "schemas" / name).read_text())
    assert on_disk == model.model_json_schema()


def snb_api(requests: list[str]):
    """Fake SNB data portal API (synthetic values)."""
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        cube = request.url.path.split("/")[3]
        if cube == "amarbma":
            values = [
                {"date": f"{y}-{m:02d}", "value": 2.0 + (y - 2022) * 0.1}
                for y in (2022, 2023, 2024)
                for m in range(1, 13)
            ]
            ts = {
                "header": [{"dim": "Overview", "dimItem": "Jobless rate - Total"}],
                "metadata": {"key": "EPB@SNB.amarbma{T1}", "frequency": "P1M", "scale": ""},
                "values": values,
            }
        else:
            values = [
                {"date": f"{y}-Q{q}", "value": 100.0 * 1.02 ** (y - 2022)}
                for y in (2022, 2023, 2024)
                for q in range(1, 5)
            ]
            ts = {
                "header": [
                    {"dim": "Value/Change", "dimItem": "Value, in CHF millions"},
                    {"dim": "Expenditure", "dimItem": "Gross domestic product (GDP)"},
                ],
                "metadata": {"key": f"EPB@SNB.{cube}{{WMF,BBIP}}", "frequency": "P3M", "scale": ""},
                "values": values,
            }
        if "VVP" in request.url.params.get("dimSel", ""):
            ts = None  # unknown items are silently ignored by the real API
        return httpx.Response(200, json={"timeseries": [ts] if ts else []})

    return httpx.MockTransport(handler)


async def test_unemployment_is_the_annual_mean_rate(tmp_path: Path) -> None:
    requests: list[str] = []
    rt = snb_runtime(tmp_path, [], snb_api(requests))
    result = await rt.run_skill(
        "swiss-economic-indicators",
        {"indicator": "unemployment", "start_year": 2023, "end_year": 2024},
    )
    assert result.status == "success", result.error
    assert requests == [
        "https://data.snb.ch/api/cube/amarbma/data/json/en?dimSel=D0%28T1%29&fromDate=2022-01&toDate=2024-12"
    ]
    assert [(y["year"], y["value"]) for y in result.data["years"]] == [(2023, 2.1), (2024, 2.2)]
    assert result.data["headline"] == "value"
    [source] = result.sources
    assert source.dataset_id == "amarbma" and "SECO" in source.institution


async def test_real_gdp_growth_sums_quarters(tmp_path: Path) -> None:
    rt = snb_runtime(tmp_path, [], snb_api([]))
    result = await rt.run_skill(
        "swiss-economic-indicators", {"indicator": "gdp_real", "start_year": 2023, "end_year": 2024}
    )
    assert result.status == "success", result.error
    years = result.data["years"]
    assert years[0]["value"] == pytest.approx(408.0)
    assert all(y["change"] == pytest.approx(0.02) for y in years)
    assert result.data["headline"] == "change"
    assert result.sources[0].dataset_id == "gdprpq"


def test_missing_series_is_an_error() -> None:
    with pytest.raises(ToolError, match="expected one series"):
        swiss.series_observations([{"timeseries": []}], "EPB@SNB.gdpap{VVP,BBIP}", "gdpap")
