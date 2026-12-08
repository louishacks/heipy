"""Purchasing power of an amount between two years, from the consumer price index (CPI).

The index levels come from `snb.economic_indicator` (BFS CPI, cube `plkopr` on the SNB
data portal). Python computes the annual mean of the 12 months of each year (the BFS
annual average) and the ratio of the two means. Only complete years are used.
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.tools.money import cents
from peritus.tools.registry import ToolRegistry
from peritus.tools.swiss import Observation
from peritus.units import RATIO
from peritus.verify import HALF_CENTIME, Tolerance, Verification, check, exact, verification

Year = Annotated[int, Field(ge=1900, le=2100)]


class PurchasingPowerInput(BaseModel):
    """What the person gives: the CPI series is retrieved by the workflow."""

    model_config = ConfigDict(extra="forbid")
    amount: Annotated[float, Field(gt=0, le=1e12)] = Field(description="Amount in CHF.")
    from_year: Year = Field(description="Year of the amount.")
    to_year: Year = Field(description="Year to compare with (later year).")

    @model_validator(mode="after")
    def _ordered(self) -> PurchasingPowerInput:
        if self.from_year >= self.to_year:
            raise ValueError("from_year must be before to_year")
        if self.to_year - self.from_year > 40:
            raise ValueError("at most 40 years apart")
        return self


class PurchasingPowerRequest(PurchasingPowerInput):
    observations: Annotated[list[Observation], Field(min_length=12, max_length=12 * 100)] = Field(
        description="Monthly CPI index levels."
    )
    sources: list[Source] = Field(default_factory=list)


class PurchasingPowerResult(BaseModel):
    amount: float
    from_year: int
    to_year: int
    cpi_from: float = Field(description="Annual mean CPI of from_year (index points).")
    cpi_to: float = Field(description="Annual mean CPI of to_year (index points).")
    equivalent_amount: float = Field(
        description="Amount needed in to_year to buy what `amount` bought in from_year."
    )
    real_value: float = Field(
        description="What `amount` held unchanged is worth in from_year prices."
    )
    cumulative_inflation: float = Field(
        description="cpi_to / cpi_from - 1, decimal: 0.05 = 5 %.", json_schema_extra=RATIO
    )
    loss_of_purchasing_power: float = Field(
        description="1 - cpi_from / cpi_to, decimal.", json_schema_extra=RATIO
    )
    method: str
    caveats: list[str]
    sources: list[Source]


def _months(observations: list[Observation], year: int) -> list[float]:
    values = {o.period: o.value for o in observations if o.period.startswith(f"{year}-")}
    if len(values) != 12 or any("Q" in p for p in values):
        raise ToolError(
            f"The CPI of {year} is not complete (12 months needed, {len(values)} found)"
        )
    return list(values.values())


def _money(x: Fraction) -> float:
    return float(cents(Decimal(x.numerator) / Decimal(x.denominator)))


def purchasing_power(params: PurchasingPowerRequest) -> PurchasingPowerResult:
    """Equivalent of an amount between two years, from the annual mean CPI."""
    a = sum((exact(v) for v in _months(params.observations, params.from_year)), Fraction(0)) / 12
    b = sum((exact(v) for v in _months(params.observations, params.to_year)), Fraction(0)) / 12
    amount = exact(params.amount)
    return PurchasingPowerResult(
        amount=params.amount,
        from_year=params.from_year,
        to_year=params.to_year,
        cpi_from=round(float(a), 4),
        cpi_to=round(float(b), 4),
        equivalent_amount=_money(amount * b / a),
        real_value=_money(amount * a / b),
        cumulative_inflation=round(float(b / a - 1), 6),
        loss_of_purchasing_power=round(float(1 - a / b), 6),
        method="annual CPI = mean of the 12 months; equivalent = amount x CPI(to) / CPI(from); "
        "real value = amount x CPI(from) / CPI(to)",
        caveats=[
            "The CPI measures an average household basket; a given household's own costs "
            "(rent, health insurance premiums) can rise faster or slower.",
            "Health insurance premiums are not in the CPI.",
        ],
        sources=params.sources,
    )


class PurchasingPowerVerifyInput(BaseModel):
    request: PurchasingPowerRequest
    computed: PurchasingPowerResult


def verify(params: PurchasingPowerVerifyInput) -> Verification:
    """Chains the yearly changes of the annual means: product of mean(y) / mean(y - 1)."""
    r, c = params.request, params.computed
    factor = Fraction(1)
    for year in range(r.from_year + 1, r.to_year + 1):
        prev = sum(map(exact, _months(r.observations, year - 1)), Fraction(0))
        now = sum(map(exact, _months(r.observations, year)), Fraction(0))
        factor *= now / prev
    amount = exact(r.amount)
    return verification(
        [
            check("equivalent_amount", amount * factor, c.equivalent_amount, HALF_CENTIME),
            check("real_value", amount / factor, c.real_value, HALF_CENTIME),
            check(
                "cumulative_inflation",
                factor - 1,
                c.cumulative_inflation,
                Tolerance(absolute=5e-7),
            ),
        ],
        "product of the yearly changes of the annual mean CPI",
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "prices.purchasing_power",
        description="Equivalent of a CHF amount between two years, from the CPI.",
    )(purchasing_power)
    registry.tool(
        "prices.verify_purchasing_power",
        description="Recompute a purchasing power result through the yearly changes.",
        kind=ValueKind.VALIDATED,
    )(verify)
