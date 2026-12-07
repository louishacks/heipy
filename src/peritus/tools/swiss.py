"""Swiss official data, retrieved through the pinned MCP servers.

Each tool here calls one MCP tool through `McpGateway`, checks the reply, normalises it
into a small typed structure and attaches its source. Values are `retrieved`: never
computed or generated here.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.tools.gateway import McpGateway
from peritus.tools.registry import ToolRegistry
from peritus.tools.stats import Point

BFS_API_BASE = "https://www.pxweb.bfs.admin.ch/api/v1"
BFS_LICENCE = (
    "BFS open data terms: free use, the source must be cited; commercial use requires "
    "permission (https://www.bfs.admin.ch/bfs/en/home/fso/swiss-federal-statistical-office/"
    "terms-of-use.html)"
)
POPULATION_TABLE = "px-x-0102010000_101"

# Region names exactly as swiss-statistics-mcp 0.9.0 expects them (CANTON_POPULATION_CODE).
Region = Literal[
    "Schweiz",
    "Zürich",
    "Bern / Berne",
    "Luzern",
    "Uri",
    "Schwyz",
    "Obwalden",
    "Nidwalden",
    "Glarus",
    "Zug",
    "Fribourg / Freiburg",
    "Solothurn",
    "Basel-Stadt",
    "Basel-Landschaft",
    "Schaffhausen",
    "Appenzell Ausserrhoden",
    "Appenzell Innerrhoden",
    "St. Gallen",
    "Graubünden / Grigioni / Grischun",
    "Aargau",
    "Thurgau",
    "Ticino",
    "Vaud",
    "Valais / Wallis",
    "Neuchâtel",
    "Genève",
    "Jura",
]
Year = Annotated[int, Field(ge=1900, le=2100)]


class PopulationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    region: Region = Field(
        default="Schweiz", description="'Schweiz' for Switzerland, or a canton name."
    )
    start_year: Year | None = Field(default=None, description="First year; default: earliest.")
    end_year: Year | None = Field(default=None, description="Last year; default: latest.")

    @model_validator(mode="after")
    def _ordered(self) -> PopulationInput:
        if self.start_year and self.end_year and self.start_year > self.end_year:
            raise ValueError("start_year must not be after end_year")
        return self


class PopulationSeries(BaseModel):
    region: str
    measure: str = "Permanent resident population (ständige Wohnbevölkerung)"
    unit: str = "persons"
    series: list[Point]
    available_years: tuple[int, int]
    table_title: str | None = None
    table_updated: str | None = None
    sources: list[Source]


def _rows(result: dict, tool: str) -> list[dict]:
    if result.get("error"):
        hint = f" ({result['hint']})" if result.get("hint") else ""
        raise ToolError(f"BFS ({tool}): {result['error']}{hint}", retryable=False)
    rows = result.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ToolError(f"BFS ({tool}) returned no rows")
    if result.get("truncated"):
        raise ToolError(f"BFS ({tool}) truncated the table; narrow the request")
    return rows


def population_series(result: dict, request: PopulationInput) -> list[Point]:
    """One point per year from a `bfs_population` (breakdown=total) reply."""
    points: dict[int, float] = {}
    for row in _rows(result, "bfs_population"):
        try:
            year = int(str(row["Jahr"]).strip())
        except (KeyError, ValueError):
            raise ToolError(f"Unexpected bfs_population row: {row!r}"[:300]) from None
        value = row.get("Wert")
        if value is None:
            continue  # missing in the source: never filled in
        if year in points:
            raise ToolError(f"bfs_population returned several values for {year}")
        points[year] = float(value)
    return [Point(period=y, value=v) for y, v in sorted(points.items())]


def make_population(gateway: Callable[[], McpGateway]):
    async def population(params: PopulationInput) -> PopulationSeries:
        """Yearly permanent resident population of Switzerland or a canton (BFS)."""
        arguments = {"params": {"region": params.region, "breakdown": "total"}}
        recording = await gateway().call("swiss_statistics", "bfs_population", arguments)
        all_points = population_series(recording.result, params)
        if not all_points:
            raise ToolError(f"BFS has no population values for {params.region}")
        first, last = all_points[0].period, all_points[-1].period
        start = params.start_year or first
        end = params.end_year or last
        if start < first or end > last:
            raise ToolError(
                f"BFS population data for {params.region} covers {first}-{last}; "
                f"{start}-{end} was requested"
            )
        points = [p for p in all_points if start <= p.period <= end]
        if not points:
            raise ToolError(f"No BFS population values for {params.region} in {start}-{end}")
        result = recording.result
        source = Source(
            url=f"{BFS_API_BASE}/de/{POPULATION_TABLE}/{POPULATION_TABLE}.px",
            institution="Swiss Federal Statistical Office (BFS)",
            dataset_id=POPULATION_TABLE,
            title=result.get("title") or None,
            retrieved_at=recording.recorded_at,
            period=f"{points[0].period}-{points[-1].period}",
            units="persons",
            methodology=result.get("note") or None,
            licence=BFS_LICENCE,
        )
        return PopulationSeries(
            region=params.region,
            series=points,
            available_years=(first, last),
            table_title=result.get("title") or None,
            table_updated=result.get("updated") or None,
            sources=[source],
        )

    return population


def register(registry: ToolRegistry, gateway: McpGateway | None = None) -> None:
    def current() -> McpGateway:
        return gateway or McpGateway.from_env()

    registry.tool(
        "bfs.population",
        description="Yearly permanent resident population of Switzerland or a canton, from the "
        "BFS STAT-TAB table px-x-0102010000_101 (via swiss-statistics-mcp).",
        kind=ValueKind.RETRIEVED,
        network=True,
    )(make_population(current))
