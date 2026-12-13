"""Daily exchange rates of the Swiss franc, from the ECB euro reference rates.

The SNB publishes monthly and annual averages only, and the daily rates of the Federal
Office for Customs (BAZG) are SIX data whose reuse is not allowed. The ECB publishes a
reference rate of about 30 currencies against the euro every working day (around 16:00
CET), free to reuse when the source is quoted. A CHF rate of another currency is a cross
rate computed by Python: CHF per unit = (CHF per EUR) / (currency per EUR), both of the
same day. It is not an official Swiss rate; for VAT and customs the BAZG rates apply.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Awaitable, Callable
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from heipy.errors import ToolError
from heipy.result import Source, ValueKind
from heipy.tools.gateway import DataGateway
from heipy.tools.registry import ToolRegistry
from heipy.verify import Tolerance, Verification, check, exact, verification

Currency = Literal[
    "EUR", "USD", "GBP", "JPY", "CNY", "CAD", "AUD", "NZD", "SEK", "NOK", "DKK", "PLN",
    "CZK", "HUF", "RON", "BGN", "TRY", "ISK", "BRL", "MXN", "INR", "IDR", "ILS", "KRW",
    "MYR", "PHP", "SGD", "THB", "HKD", "ZAR",
]  # fmt: skip
LOOKBACK_DAYS = 10  # holidays and weekends: the last rate on or before the date
ECB_LICENCE = (
    "ECB policy on the reuse of ESCB statistics: free reuse, source quoted "
    "(https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/"
    "html/usage_policy.en.html)"
)
FIRST_DAY = dt.date(1999, 1, 4)


class DailyRateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: Currency = Field(description="Foreign currency, ISO code (EUR, USD, GBP...).")
    date: dt.date = Field(description="Day of the rate (the last working day before, if none).")
    amount: Annotated[float, Field(gt=0, le=1e12)] | None = Field(
        default=None, description="Amount to convert, in `direction`."
    )
    direction: Literal["to_chf", "from_chf"] = Field(
        default="to_chf", description="to_chf: amount in the foreign currency; from_chf: in CHF."
    )


class EcbObservations(BaseModel):
    """ECB reference rates (units of a currency per EUR) by day, as published."""

    currency: str
    days: list[str]
    chf_per_eur: list[float | None]
    currency_per_eur: list[float | None] = Field(description="Empty for EUR.")
    sources: list[Source]


def _series(result: dict[str, Any]) -> dict[str, dict[str, float]]:
    """{currency: {day: value}} from an SDMX-JSON reply (format=jsondata)."""
    try:
        structure = result["structure"]["dimensions"]
        currencies = [v["id"] for v in structure["series"][1]["values"]]
        days = [v["id"] for v in structure["observation"][0]["values"]]
        series = result["dataSets"][0]["series"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ToolError("ECB reply in an unexpected shape") from exc
    out: dict[str, dict[str, float]] = {}
    for key, s in series.items():
        currency = currencies[int(key.split(":")[1])]
        out[currency] = {
            days[int(i)]: float(v[0])
            for i, v in s["observations"].items()
            if v and v[0] is not None
        }
    return out


def make_daily_rates(
    gateway: Callable[[], DataGateway],
) -> Callable[[DailyRateInput], Awaitable[EcbObservations]]:
    async def daily_rates(params: DailyRateInput) -> EcbObservations:
        """ECB reference rates of CHF (and of the currency) over the days before `date`."""
        if params.date < FIRST_DAY:
            raise ToolError("ECB reference rates start on 1999-01-04")
        if params.date > dt.date.today():
            raise ToolError("No rate for a future day")
        start = params.date - dt.timedelta(days=LOOKBACK_DAYS)
        keys = "CHF" if params.currency == "EUR" else f"CHF+{params.currency}"
        path = f"data/EXR/D.{keys}.EUR.SP00.A"
        query = {
            "startPeriod": start.isoformat(),
            "endPeriod": params.date.isoformat(),
            "format": "jsondata",
            "detail": "dataonly",
        }
        recording = await gateway().fetch_json("ecb_api", path, query)
        series = _series(recording.result)
        days = sorted(series.get("CHF", {}))
        if not days:
            raise ToolError(f"No ECB rate between {start} and {params.date}")
        other = series.get(params.currency, {}) if params.currency != "EUR" else {}
        if params.currency != "EUR" and not other:
            raise ToolError(f"The ECB publishes no {params.currency} rate for these days")
        return EcbObservations(
            currency=params.currency,
            days=days,
            chf_per_eur=[series["CHF"].get(d) for d in days],
            currency_per_eur=[other.get(d) for d in days] if params.currency != "EUR" else [],
            sources=[
                Source(
                    url=f"https://data-api.ecb.europa.eu/service/{path}",
                    institution="European Central Bank (ECB)",
                    dataset_id=f"EXR.D.{keys}.EUR.SP00.A",
                    title="ECB euro foreign exchange reference rates (daily, about 16:00 CET)",
                    retrieved_at=recording.recorded_at,
                    period=f"{days[0]} to {days[-1]}",
                    units="units of currency per EUR",
                    licence=ECB_LICENCE,
                )
            ],
        )

    return daily_rates


class CrossRateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: DailyRateInput
    observations: EcbObservations


class CrossRateResult(BaseModel):
    currency: str
    requested_date: str
    rate_date: str = Field(description="Day of the ECB rate used (the last one on or before).")
    chf_per_unit: float = Field(
        description="CHF for 1 unit of the currency (6 significant digits)."
    )
    units_per_chf: float = Field(
        description="Units of the currency for 1 CHF (6 significant digits)."
    )
    chf_per_eur: float
    currency_per_eur: float | None
    amount: float | None
    converted: float | None = Field(description="The amount converted, rounded to 0.01.")
    converted_currency: str | None
    method: str
    caveats: list[str]
    sources: list[Source]


def _day_used(obs: EcbObservations, day: dt.date) -> tuple[str, Fraction, Fraction]:
    """(day, CHF per EUR, currency per EUR) of the last day with both rates."""
    for i in range(len(obs.days) - 1, -1, -1):
        if obs.days[i] > day.isoformat():
            continue
        chf = obs.chf_per_eur[i]
        cur = obs.currency_per_eur[i] if obs.currency_per_eur else 1.0
        if chf is not None and cur is not None:
            return obs.days[i], exact(chf), exact(cur)
    raise ToolError(f"No ECB rate on or shortly before {day}")


def _money(x: Fraction) -> float:
    d = Decimal(x.numerator) / Decimal(x.denominator)
    return float(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _significant(x: Fraction) -> float:
    return float(f"{float(x):.6g}")


def cross_rate(params: CrossRateInput) -> CrossRateResult:
    """CHF per unit of the currency on a day, and an amount converted with it."""
    req, obs = params.request, params.observations
    if obs.currency != req.currency:
        raise ToolError("The rates are not those of the requested currency")
    day, chf, cur = _day_used(obs, req.date)
    rate = chf / cur  # CHF per unit
    converted = None
    if req.amount is not None:
        a = exact(req.amount)
        converted = _money(a * rate if req.direction == "to_chf" else a / rate)
    caveats = [
        "Computed from the ECB euro reference rates (CHF per EUR divided by the currency per "
        "EUR): not an official Swiss rate. For VAT and customs, the BAZG daily rates apply.",
        "Banks and card issuers add a margin to reference rates.",
    ]
    if day != req.date.isoformat():
        caveats.insert(0, f"No ECB rate on {req.date} (weekend or holiday): rate of {day} used.")
    return CrossRateResult(
        currency=req.currency,
        requested_date=req.date.isoformat(),
        rate_date=day,
        chf_per_unit=_significant(rate),
        units_per_chf=_significant(1 / rate),
        chf_per_eur=float(chf),
        currency_per_eur=float(cur) if req.currency != "EUR" else None,
        amount=req.amount,
        converted=converted,
        converted_currency=None
        if req.amount is None
        else "CHF"
        if req.direction == "to_chf"
        else req.currency,
        method="CHF per unit = (CHF per EUR) / (currency per EUR), ECB rates of the same day; "
        "amounts rounded to 0.01 at the end",
        caveats=caveats,
        sources=obs.sources,
    )


class CrossRateVerifyInput(BaseModel):
    request: DailyRateInput
    observations: EcbObservations
    computed: CrossRateResult


def verify(params: CrossRateVerifyInput) -> Verification:
    """Recompute from the day the result names: its two ECB rates, in Decimal."""
    obs, c = params.observations, params.computed
    if c.rate_date not in obs.days:
        raise ToolError("The result names a day without an ECB rate")
    i = obs.days.index(c.rate_date)
    chf = Decimal(str(obs.chf_per_eur[i]))
    cur = Decimal(str(obs.currency_per_eur[i])) if obs.currency_per_eur else Decimal(1)
    rate = chf / cur
    checks = [check("chf_per_unit", rate, c.chf_per_unit, Tolerance(relative=5e-6))]
    req = params.request
    if req.amount is not None and c.converted is not None:
        a = Decimal(str(req.amount))
        expected = a * rate if req.direction == "to_chf" else a / rate
        checks.append(check("converted", expected, c.converted, Tolerance(absolute=0.005 + 1e-9)))
    return verification(
        checks,
        "Decimal recomputation from the ECB rates of the day used",
        conditions={"rate day not after the requested day": c.rate_date <= c.requested_date},
    )


def register(registry: ToolRegistry, gateway: DataGateway | None = None) -> None:
    def current() -> DataGateway:
        return gateway or DataGateway.from_env()

    registry.tool(
        "ecb.daily_rates",
        description="ECB euro reference rates of CHF and of a currency over the days up to a "
        "date (data-api.ecb.europa.eu).",
        kind=ValueKind.RETRIEVED,
        network=True,
    )(make_daily_rates(current))
    registry.tool(
        "fx.daily_cross_rate",
        description="CHF per unit of a currency on a day, from the ECB rates, and a conversion.",
    )(cross_rate)
    registry.tool(
        "fx.verify_daily_cross_rate",
        description="Recompute a daily CHF cross rate in Decimal.",
        kind=ValueKind.VALIDATED,
    )(verify)
