"""Swiss official data, retrieved through the pinned MCP servers.

Each tool here calls one MCP tool through `DataGateway`, checks the reply, normalises it
into a small typed structure and attaches its source. Values are `retrieved`: never
computed or generated here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.tools.gateway import DataGateway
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


def _rows(result: dict[str, Any], tool: str) -> list[dict[str, Any]]:
    if result.get("error"):
        hint = f" ({result['hint']})" if result.get("hint") else ""
        # STAT-TAB often times out on the first, uncached query; a retry usually works.
        timeout = "Zeitüberschreitung" in result["error"] or "timeout" in result["error"].lower()
        raise ToolError(f"BFS ({tool}): {result['error']}{hint}", retryable=timeout)
    rows = result.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ToolError(f"BFS ({tool}) returned no rows")
    if result.get("truncated"):
        raise ToolError(f"BFS ({tool}) truncated the table; narrow the request")
    return rows


def population_series(result: dict[str, Any], request: PopulationInput) -> list[Point]:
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


def make_population(
    gateway: Callable[[], DataGateway],
) -> Callable[[PopulationInput], Awaitable[PopulationSeries]]:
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


# --------------------------------------------------------------------------- SNB

SNB_PORTAL = "https://data.snb.ch"
SNB_INSTITUTION = "Swiss National Bank (SNB)"
SNB_LICENCE = "SNB data portal terms of use (https://data.snb.ch); cite the SNB as the source"
CPI_CUBE = "plkopr"
CPI_WINDOW_YEARS = 2  # swiss-snb-mcp cuts cube data at 8000 characters
# swiss-snb-mcp 0.5.0 validates inputs in strict mode and rejects "lang" sent as a JSON
# string (it expects its Language enum). Its default language, German, is used instead.
_JSON_BLOCK = re.compile(r"```json\n(.*?)\n```", re.DOTALL)

Currency = Literal[
    "EUR",
    "USD",
    "GBP",
    "JPY",
    "CNY",
    "CAD",
    "AUD",
    "NZD",
    "SGD",
    "HKD",
    "KRW",
    "MYR",
    "THB",
    "NOK",
    "SEK",
    "DKK",
    "CZK",
    "HUF",
    "PLN",
    "TRY",
    "RUB",
    "ZAR",
    "BRL",
    "MXN",
    "ARS",
    "XDR",
]
PER_100 = {
    "JPY",
    "CNY",
    "HKD",
    "KRW",
    "MYR",
    "THB",
    "NOK",
    "SEK",
    "DKK",
    "CZK",
    "HUF",
    "PLN",
    "TRY",
    "BRL",
    "MXN",
}


def snb_payload(result: dict[str, Any], tool: str) -> dict[str, Any]:
    """The JSON block of a swiss-snb-mcp reply (they answer in Markdown)."""
    if "text" not in result:
        return result
    text = str(result["text"])
    if text.startswith("Error"):
        raise ToolError(f"SNB ({tool}): {text[:300]}", retryable="timed out" in text)
    if "(truncated" in text:
        raise ToolError(f"SNB ({tool}): the server truncated its reply; use a narrower range")
    match = _JSON_BLOCK.search(text)
    if not match:
        raise ToolError(f"SNB ({tool}): no data in the reply: {text[:200]!r}")
    try:
        data: dict[str, Any] = json.loads(match.group(1))
        return data
    except ValueError as exc:
        raise ToolError(f"SNB ({tool}): unreadable data block: {exc}") from exc


class Observation(BaseModel):
    period: Annotated[str, Field(pattern=r"^\d{4}-((0[1-9]|1[0-2])|Q[1-4])$")]
    value: float


Indicator = Literal["inflation", "unemployment", "gdp_real", "gdp_nominal"]


@dataclass(frozen=True)
class IndicatorSpec:
    cube: str
    items: str  # dimSel items, e.g. "WMF,BBIP"; also the series key EPB@SNB.<cube>{<items>}
    dim_sel: str  # SNB API dimension selection, e.g. "D0(WMF),D1(BBIP)"
    frequency: Literal["monthly", "quarterly"]
    aggregation: Literal["mean", "sum"]
    headline: Literal["change", "value"]
    measure: str
    unit: str
    origin: str  # who produces the statistic
    via_mcp: bool  # True: swiss-snb-mcp; False: SNB data portal API directly


INDICATORS: dict[str, IndicatorSpec] = {
    "inflation": IndicatorSpec(
        cube=CPI_CUBE,
        items="LD2010100",
        dim_sel="",
        frequency="monthly",
        aggregation="mean",
        headline="change",
        measure="Annual inflation: change of the annual average consumer price index (CPI)",
        unit="index points",
        origin="Swiss Federal Statistical Office (BFS)",
        via_mcp=True,
    ),
    "unemployment": IndicatorSpec(
        cube="amarbma",
        items="T1",
        dim_sel="D0(T1)",
        frequency="monthly",
        aggregation="mean",
        headline="value",
        measure="Registered unemployment rate (jobless rate, SECO), annual average of the "
        "monthly rates, not seasonally adjusted",
        unit="% of the labour force",
        origin="State Secretariat for Economic Affairs (SECO)",
        via_mcp=False,
    ),
    "gdp_real": IndicatorSpec(
        cube="gdprpq",
        items="WMF,BBIP",
        dim_sel="D0(WMF),D1(BBIP)",
        frequency="quarterly",
        aggregation="sum",
        headline="change",
        measure="Real GDP growth: change of the sum of the four seasonally and calendar "
        "adjusted quarters (prices of the reference year 2020)",
        unit="CHF millions, prices of 2020",
        origin="State Secretariat for Economic Affairs (SECO)",
        via_mcp=False,
    ),
    "gdp_nominal": IndicatorSpec(
        cube="gdpap",
        items="WMF,BBIP",
        dim_sel="D0(WMF),D1(BBIP)",
        frequency="quarterly",
        aggregation="sum",
        headline="value",
        measure="Nominal GDP: sum of the four seasonally and calendar adjusted quarters",
        unit="CHF millions",
        origin="State Secretariat for Economic Affairs (SECO)",
        via_mcp=False,
    ),
}


class IndicatorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    indicator: Indicator = Field(
        default="inflation",
        description="inflation (CPI), unemployment (registered rate), gdp_real (real GDP "
        "growth) or gdp_nominal (GDP in CHF).",
    )
    start_year: Year = Field(description="First year to report.")
    end_year: Year = Field(description="Last year to report.")

    @model_validator(mode="after")
    def _ordered(self) -> IndicatorInput:
        if self.start_year > self.end_year:
            raise ValueError("start_year must not be after end_year")
        if self.end_year - self.start_year > 40:
            raise ValueError("at most 40 years at a time")
        return self


class IndicatorSeries(BaseModel):
    indicator: str
    measure: str
    unit: str
    frequency: Literal["monthly", "quarterly"]
    aggregation: Literal["mean", "sum"]
    headline: Literal["change", "value"]
    observations: list[Observation]
    sources: list[Source]


def series_observations(
    payloads: list[dict[str, Any]], key: str, cube: str
) -> tuple[str, list[Observation]]:
    """Values of the one series whose metadata key is `key`, merged across payloads.

    The SNB API silently ignores unknown dimension items, so a missing series is an error.
    """
    label = ""
    points: dict[str, float] = {}
    for payload in payloads:
        matches = [
            ts for ts in payload.get("timeseries", []) if ts.get("metadata", {}).get("key") == key
        ]
        if len(matches) != 1:
            raise ToolError(f"SNB {cube}: expected one series {key}, found {len(matches)}")
        ts = matches[0]
        name = " | ".join(str(h.get("dimItem", "")) for h in ts.get("header", []))
        if label and name != label:
            raise ToolError(f"SNB {cube}: the series changed between requests ({label} / {name})")
        label = name
        for v in ts.get("values", []):
            if v.get("value") is None:
                continue
            period = str(v["date"])
            if period in points and points[period] != float(v["value"]):
                raise ToolError(f"SNB {cube}: two values for {period}")
            points[period] = float(v["value"])
    return label, [Observation(period=p, value=x) for p, x in sorted(points.items())]


async def _fetch_mcp_cpi(gateway: DataGateway, first: int, last: int) -> list[Any]:
    windows = [
        (y, min(y + CPI_WINDOW_YEARS - 1, last)) for y in range(first, last + 1, CPI_WINDOW_YEARS)
    ]
    arguments = [
        {"params": {"cube_id": CPI_CUBE, "from_date": f"{a}-01", "to_date": f"{b}-12"}}
        for a, b in windows
    ]
    recordings = await gateway.call_many("swiss_snb", "snb_get_cube_data", arguments)
    return [(r, snb_payload(r.result, "snb_get_cube_data")) for r in recordings]


def make_indicator(
    gateway: Callable[[], DataGateway],
) -> Callable[[IndicatorInput], Awaitable[IndicatorSeries]]:
    async def economic_indicator(params: IndicatorInput) -> IndicatorSeries:
        """Monthly or quarterly values of a Swiss economic indicator from the SNB data portal,
        from the year before `start_year` (needed for the first annual change)."""
        spec = INDICATORS[params.indicator]
        first, last = params.start_year - 1, params.end_year
        if spec.via_mcp:
            fetched = await _fetch_mcp_cpi(gateway(), first, last)
            url = f"{SNB_PORTAL}/api/cube/{spec.cube}"
        else:
            start, end = (
                (f"{first}-01", f"{last}-12")
                if spec.frequency == "monthly"
                else (f"{first}-Q1", f"{last}-Q4")
            )
            query = {"dimSel": spec.dim_sel, "fromDate": start, "toDate": end}
            path = f"cube/{spec.cube}/data/json/en"
            recording = await gateway().fetch_json("snb_api", path, query)
            fetched = [(recording, recording.result)]
            url = f"{SNB_PORTAL}/api/{path}?dimSel={spec.dim_sel}"
        key = f"EPB@SNB.{spec.cube}{{{spec.items}}}"
        label, points = series_observations([p for _, p in fetched], key, spec.cube)
        if not points:
            raise ToolError(f"SNB has no {params.indicator} values for {first}-{last}")
        source = Source(
            url=url,
            institution=f"{spec.origin}, via the SNB data portal",
            dataset_id=spec.cube,
            title=label,
            retrieved_at=min(r.recorded_at for r, _ in fetched),
            period=f"{points[0].period} to {points[-1].period}",
            units=spec.unit,
            licence=SNB_LICENCE,
        )
        return IndicatorSeries(
            indicator=params.indicator,
            measure=spec.measure,
            unit=spec.unit,
            frequency=spec.frequency,
            aggregation=spec.aggregation,
            headline=spec.headline,
            observations=points,
            sources=[source],
        )

    return economic_indicator


class ExchangeRateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: Currency = Field(default="EUR", description="Foreign currency, ISO code.")
    start_year: Year
    end_year: Year

    @model_validator(mode="after")
    def _ordered(self) -> ExchangeRateInput:
        if self.start_year > self.end_year:
            raise ValueError("start_year must not be after end_year")
        return self


class AnnualSeries(BaseModel):
    measure: str
    unit: str
    series: list[Point]
    sources: list[Source]


def make_exchange_rates(
    gateway: Callable[[], DataGateway],
) -> Callable[[ExchangeRateInput], Awaitable[AnnualSeries]]:
    async def exchange_rates(params: ExchangeRateInput) -> AnnualSeries:
        """Annual average exchange rate of a currency in CHF (SNB cube devkua)."""
        per = 100 if params.currency in PER_100 else 1
        snb_id = f"{params.currency}{per}"
        arguments = {
            "params": {
                "currencies": [snb_id],
                "from_year": str(params.start_year),
                "to_year": str(params.end_year),
            }
        }
        recording = await gateway().call("swiss_snb", "snb_get_annual_exchange_rates", arguments)
        payload = snb_payload(recording.result, "snb_get_annual_exchange_rates")
        series = payload.get("timeseries") or []
        if len(series) != 1:
            raise ToolError(
                f"SNB: expected one exchange-rate series for {snb_id}, found {len(series)}"
            )
        values = [
            Point(period=int(str(v["date"])[:4]), value=float(v["value"]))
            for v in series[0].get("values", [])
            if v.get("value") is not None
            and params.start_year <= int(str(v["date"])[:4]) <= params.end_year
        ]
        if not values:
            raise ToolError(
                f"SNB has no annual {params.currency} rate for {params.start_year}-{params.end_year}"
            )
        unit = f"CHF per {per} {params.currency}"
        source = Source(
            url=f"{SNB_PORTAL}/api/cube/devkua",
            institution=SNB_INSTITUTION,
            dataset_id="devkua",
            title=f"Foreign exchange rates, annual averages: {series[0].get('currency', snb_id)}",
            retrieved_at=recording.recorded_at,
            period=f"{values[0].period}-{values[-1].period}",
            units=unit,
            licence=SNB_LICENCE,
        )
        return AnnualSeries(
            measure=f"Annual average exchange rate, {params.currency} in CHF",
            unit=unit,
            series=values,
            sources=[source],
        )

    return exchange_rates


def register(registry: ToolRegistry, gateway: DataGateway | None = None) -> None:
    def current() -> DataGateway:
        return gateway or DataGateway.from_env()

    registry.tool(
        "bfs.population",
        description="Yearly permanent resident population of Switzerland or a canton, from the "
        "BFS STAT-TAB table px-x-0102010000_101 (via swiss-statistics-mcp).",
        kind=ValueKind.RETRIEVED,
        network=True,
    )(make_population(current))
    registry.tool(
        "snb.economic_indicator",
        description="Monthly or quarterly values of a Swiss economic indicator (inflation, "
        "unemployment, real or nominal GDP) from the SNB data portal, from the year before "
        "start_year.",
        kind=ValueKind.RETRIEVED,
        network=True,
    )(make_indicator(current))
    registry.tool(
        "snb.exchange_rates_annual",
        description="Annual average exchange rate of a currency in CHF (SNB cube devkua, via "
        "swiss-snb-mcp).",
        kind=ValueKind.RETRIEVED,
        network=True,
    )(make_exchange_rates(current))
