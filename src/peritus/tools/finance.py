"""Deterministic financial primitives.

Rates are decimals (0.05 = 5 %). Rates are nominal annual rates, compounded
`compounding_per_year` (or `payments_per_year`) times a year. Calculations use
numpy-financial; `verify` recomputes every result with an independent closed-form
implementation so a workflow can check numerical consistency.

Currency amounts are rounded to 2 decimals and ratios to 10 decimals in outputs.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Annotated, Any, Literal

import numpy_financial as npf
from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

from peritus.result import ValueKind
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO

Rate = Annotated[
    float,
    Field(
        ge=-0.99,
        le=1.0,
        description="Decimal rate, e.g. 0.05 for 5 %. Limited to -99 %..100 %.",
        json_schema_extra=RATIO,
    ),
]
Years = Annotated[float, Field(gt=0, le=200, description="Duration in years (may be fractional).")]
Amount = Annotated[float, Field(ge=0, le=1e15)]
PerYear = Annotated[int, Field(ge=1, le=365)]
Currency = Annotated[str, Field(min_length=3, max_length=3, pattern="^[A-Z]{3}$")]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: Currency = "CHF"


class CompoundInterestInput(_Input):
    operation: Literal["compound_interest"]
    principal: Amount
    annual_rate: Rate
    years: Years
    compounding_per_year: PerYear = 1


class FutureValueInput(_Input):
    operation: Literal["future_value"]
    present_value: Amount = 0.0
    annual_rate: Rate
    years: Years
    periodic_payment: Amount = 0.0
    payments_per_year: PerYear = 1
    payment_timing: Literal["end", "begin"] = "end"


class PresentValueInput(_Input):
    operation: Literal["present_value"]
    future_value: Amount
    annual_rate: Rate
    years: Years
    periodic_payment: Amount = 0.0
    payments_per_year: PerYear = 1
    payment_timing: Literal["end", "begin"] = "end"


class InflationInput(_Input):
    operation: Literal["inflation_adjustment"]
    amount: Amount
    direction: Literal["purchasing_power", "future_cost"] = "purchasing_power"
    annual_inflation_rate: Rate | None = None
    years: Years | None = None
    yearly_rates: Annotated[list[Rate], Field(min_length=1, max_length=200)] | None = None

    @model_validator(mode="after")
    def _one_rate_form(self) -> InflationInput:
        constant = self.annual_inflation_rate is not None or self.years is not None
        if self.yearly_rates is not None and constant:
            raise ValueError("give either yearly_rates or annual_inflation_rate + years, not both")
        if self.yearly_rates is None and (self.annual_inflation_rate is None or self.years is None):
            raise ValueError("give annual_inflation_rate and years, or yearly_rates")
        return self


class GrowthRateInput(_Input):
    operation: Literal["growth_rate"]
    start_value: Annotated[float, Field(gt=0, le=1e15)]
    end_value: Annotated[float, Field(ge=0, le=1e15)]
    years: Years | None = None


class PaymentInput(_Input):
    """Regular payment that reaches a savings goal or repays a loan."""

    operation: Literal["payment"]
    purpose: Literal["savings_goal", "loan_repayment"] = "savings_goal"
    target_amount: Amount = Field(0.0, description="Savings goal (ignored for a loan).")
    present_value: Amount = Field(0.0, description="Amount already saved, or the loan principal.")
    annual_rate: Rate
    years: Years
    payments_per_year: PerYear = 12
    payment_timing: Literal["end", "begin"] = "end"

    @model_validator(mode="after")
    def _amounts(self) -> PaymentInput:
        if self.purpose == "savings_goal" and self.target_amount <= 0:
            raise ValueError("a savings goal needs target_amount > 0")
        if self.purpose == "loan_repayment" and self.present_value <= 0:
            raise ValueError("a loan repayment needs present_value (the principal) > 0")
        return self


FinanceRequest = Annotated[
    CompoundInterestInput
    | FutureValueInput
    | PresentValueInput
    | InflationInput
    | GrowthRateInput
    | PaymentInput,
    Field(discriminator="operation"),
]


class CalculateInput(RootModel[FinanceRequest]):
    """One financial calculation, selected by `operation`."""


class YearBalance(BaseModel):
    year: int
    balance: float


RATIO_DETAILS = (
    "rate_per_period",
    "cumulative_inflation",
    "average_annual_inflation",
    "total_change",
    "cagr",
)


class FinanceResult(BaseModel):
    operation: str
    result: float = Field(description="The headline value.")
    unit: str = Field(description="Currency code, or 'ratio' for rates.")
    details: dict[str, float | None] = Field(
        json_schema_extra={"units": dict.fromkeys(RATIO_DETAILS, "ratio")}
    )
    formula: str
    assumptions: list[str]
    schedule: list[YearBalance] = Field(default_factory=list)
    display: str = Field(default="", description="The result formatted for people.")

    @model_validator(mode="after")
    def _format(self) -> FinanceResult:
        if not self.display:
            if self.unit == "ratio":
                self.display = f"{self.result * 100:.2f} %"
            else:
                self.display = f"{self.unit} {self.result:,.2f}".replace(",", "'")
        return self


class VerifyInput(BaseModel):
    request: FinanceRequest
    computed: FinanceResult


class Verification(BaseModel):
    consistent: bool
    expected: float
    actual: float
    abs_difference: float
    tolerance: float
    method: str


# --------------------------------------------------------------------------- helpers


def _money(x: float) -> float:
    return round(float(x), 2)


def _ratio(x: float) -> float:
    return round(float(x), 10)


def _when(timing: str) -> str:
    return "begin" if timing == "begin" else "end"


def _schedule(principal: float, rate: float, per_year: int, years: float) -> list[YearBalance]:
    return [
        YearBalance(year=y, balance=_money(npf.fv(rate / per_year, per_year * y, 0, -principal)))
        for y in range(1, math.floor(years) + 1)
    ]


def _inflation_factor(req: InflationInput) -> float:
    if req.yearly_rates is not None:
        return float(math.prod(1 + r for r in req.yearly_rates))
    return float((1 + req.annual_inflation_rate) ** req.years)  # type: ignore[operator]


# --------------------------------------------------------------------------- calculations


def compound_interest(req: CompoundInterestInput) -> FinanceResult:
    n, i = req.compounding_per_year, req.annual_rate / req.compounding_per_year
    final = float(npf.fv(i, n * req.years, 0, -req.principal))
    return FinanceResult(
        operation=req.operation,
        result=_money(final),
        unit=req.currency,
        details={
            "principal": _money(req.principal),
            "final_amount": _money(final),
            "interest_earned": _money(final - req.principal),
            "periods": float(n * req.years),
            "rate_per_period": _ratio(i),
        },
        formula="A = P * (1 + r/n)^(n*t)",
        assumptions=[
            f"Nominal annual rate {req.annual_rate:.4%}, compounded {n} time(s) per year.",
            "No withdrawals, contributions, fees or taxes.",
        ],
        schedule=_schedule(req.principal, req.annual_rate, n, req.years),
    )


def future_value(req: FutureValueInput) -> FinanceResult:
    m, i = req.payments_per_year, req.annual_rate / req.payments_per_year
    nper = m * req.years
    fv = float(
        npf.fv(i, nper, -req.periodic_payment, -req.present_value, when=_when(req.payment_timing))
    )
    contributions = req.periodic_payment * nper
    return FinanceResult(
        operation=req.operation,
        result=_money(fv),
        unit=req.currency,
        details={
            "future_value": _money(fv),
            "total_contributions": _money(req.present_value + contributions),
            "growth": _money(fv - req.present_value - contributions),
            "periods": float(nper),
            "rate_per_period": _ratio(i),
        },
        formula="FV = PV*(1+i)^N + PMT*((1+i)^N - 1)/i * (1+i if payments at period start)",
        assumptions=[
            f"Nominal annual rate {req.annual_rate:.4%}, compounded {m} time(s) per year, "
            f"once per payment period; payments at period {req.payment_timing}.",
            "No fees or taxes.",
        ],
        schedule=_schedule(req.present_value, req.annual_rate, m, req.years)
        if req.periodic_payment == 0
        else [],
    )


def present_value(req: PresentValueInput) -> FinanceResult:
    m, i = req.payments_per_year, req.annual_rate / req.payments_per_year
    nper = m * req.years
    pv = -float(
        npf.pv(i, nper, -req.periodic_payment, req.future_value, when=_when(req.payment_timing))
    )
    assumptions = [
        f"Nominal annual discount rate {req.annual_rate:.4%}, compounded {m} time(s) per year; "
        f"payments at period {req.payment_timing}.",
    ]
    if pv < 0:
        assumptions.append(
            "The result is negative: the periodic payments alone exceed the target amount."
        )
    return FinanceResult(
        operation=req.operation,
        result=_money(pv),
        unit=req.currency,
        details={
            "present_value": _money(pv),
            "future_value": _money(req.future_value),
            "discount": _money(req.future_value - pv),
            "periods": float(nper),
            "rate_per_period": _ratio(i),
        },
        formula="PV = (FV - PMT*((1+i)^N - 1)/i * (1+i if begin)) / (1+i)^N",
        assumptions=assumptions,
    )


def inflation_adjustment(req: InflationInput) -> FinanceResult:
    factor = _inflation_factor(req)
    if req.direction == "future_cost":
        value, formula = req.amount * factor, "cost = amount * prod(1 + inflation_k)"
        meaning = "What the amount will cost after the period, in nominal terms."
    else:
        value, formula = req.amount / factor, "real value = amount / prod(1 + inflation_k)"
        meaning = "Purchasing power of the amount, in money of the start of the period."
    years = len(req.yearly_rates) if req.yearly_rates is not None else req.years
    return FinanceResult(
        operation=req.operation,
        result=_money(value),
        unit=req.currency,
        details={
            "amount": _money(req.amount),
            "adjusted_amount": _money(value),
            "cumulative_inflation": _ratio(factor - 1),
            "average_annual_inflation": _ratio(factor ** (1 / years) - 1) if years else None,
            "years": float(years) if years else None,
        },
        formula=formula,
        assumptions=[meaning, "Inflation rates are given by the caller, not retrieved."],
    )


def growth_rate(req: GrowthRateInput) -> FinanceResult:
    total = req.end_value / req.start_value - 1
    details: dict[str, float | None] = {
        "start_value": req.start_value,
        "end_value": req.end_value,
        "total_change": _ratio(total),
        "cagr": None,
    }
    if req.years is not None:
        cagr = (req.end_value / req.start_value) ** (1 / req.years) - 1
        details["cagr"] = _ratio(cagr)
        return FinanceResult(
            operation=req.operation,
            result=_ratio(cagr),
            unit="ratio",
            details=details,
            formula="CAGR = (end / start)^(1/years) - 1",
            assumptions=["Constant compound growth between the two values."],
        )
    return FinanceResult(
        operation=req.operation,
        result=_ratio(total),
        unit="ratio",
        details=details,
        formula="change = end / start - 1",
        assumptions=["Total change only: no duration given, so no annual rate."],
    )


def payment(req: PaymentInput) -> FinanceResult:
    m, i = req.payments_per_year, req.annual_rate / req.payments_per_year
    nper = m * req.years
    when = _when(req.payment_timing)
    assumptions = [
        f"Nominal annual rate {req.annual_rate:.4%}, compounded {m} time(s) per year, "
        f"once per payment period; payments at period {req.payment_timing}.",
        "Constant rate and payment; no fees or taxes.",
    ]
    if req.purpose == "loan_repayment":
        pmt = -float(npf.pmt(i, nper, req.present_value, 0, when=when))
        total = pmt * nper
        details: dict[str, float | None] = {
            "payment": _money(pmt),
            "loan_amount": _money(req.present_value),
            "total_paid": _money(total),
            "total_interest": _money(total - req.present_value),
            "periods": float(nper),
            "rate_per_period": _ratio(i),
        }
        formula = "PMT = PV * i * (1+i)^N / ((1+i)^N - 1) (divided by 1+i if begin)"
    else:
        pmt = -float(npf.pmt(i, nper, -req.present_value, req.target_amount, when=when))
        if pmt < 0:
            pmt = 0.0
            assumptions.append("The amount already saved reaches the goal without payments.")
        total = pmt * nper
        details = {
            "payment": _money(pmt),
            "target_amount": _money(req.target_amount),
            "already_saved": _money(req.present_value),
            "total_payments": _money(total),
            "growth": _money(req.target_amount - req.present_value - total) if pmt > 0 else None,
            "periods": float(nper),
            "rate_per_period": _ratio(i),
        }
        formula = "PMT = (FV - PV*(1+i)^N) * i / ((1+i)^N - 1) (divided by 1+i if begin)"
    return FinanceResult(
        operation=req.operation,
        result=_money(pmt),
        unit=req.currency,
        details=details,
        formula=formula,
        assumptions=assumptions,
    )


_DISPATCH: dict[str, Callable[[Any], FinanceResult]] = {
    "compound_interest": compound_interest,
    "future_value": future_value,
    "present_value": present_value,
    "inflation_adjustment": inflation_adjustment,
    "growth_rate": growth_rate,
    "payment": payment,
}


def calculate(params: CalculateInput) -> FinanceResult:
    return _DISPATCH[params.root.operation](params.root)


# --------------------------------------------------------------------------- verification


def _independent(req: Any) -> float:
    """Closed-form recomputation in plain Python, without numpy-financial."""
    if isinstance(req, CompoundInterestInput):
        return float(
            req.principal
            * (1 + req.annual_rate / req.compounding_per_year)
            ** (req.compounding_per_year * req.years)
        )
    if isinstance(req, FutureValueInput | PresentValueInput):
        i, n = req.annual_rate / req.payments_per_year, req.payments_per_year * req.years
        growth = (1 + i) ** n
        annuity = n if i == 0 else (growth - 1) / i
        if req.payment_timing == "begin":
            annuity *= 1 + i
        if isinstance(req, FutureValueInput):
            return float(req.present_value * growth + req.periodic_payment * annuity)
        return float((req.future_value - req.periodic_payment * annuity) / growth)
    if isinstance(req, PaymentInput):
        i, n = req.annual_rate / req.payments_per_year, req.payments_per_year * req.years
        growth = (1 + i) ** n
        annuity = n if i == 0 else (growth - 1) / i
        if req.payment_timing == "begin":
            annuity *= 1 + i
        if req.purpose == "loan_repayment":
            return float(req.present_value * growth / annuity)
        return max(0.0, float((req.target_amount - req.present_value * growth) / annuity))
    if isinstance(req, InflationInput):
        if req.yearly_rates is not None:
            log_factor = sum(math.log1p(r) for r in req.yearly_rates)
        else:  # the input validator requires both when there are no yearly rates
            assert req.years is not None and req.annual_inflation_rate is not None
            log_factor = req.years * math.log1p(req.annual_inflation_rate)
        factor = math.exp(log_factor)
        return req.amount * factor if req.direction == "future_cost" else req.amount / factor
    if isinstance(req, GrowthRateInput):
        ratio = req.end_value / req.start_value
        if req.years is None:
            return ratio - 1
        return math.expm1(math.log(ratio) / req.years) if ratio > 0 else -1.0
    raise TypeError(f"Unsupported request {type(req).__name__}")


def verify(params: VerifyInput) -> Verification:
    expected = _independent(params.request)
    actual = params.computed.result
    # Ratios are rounded to 10 decimals, amounts to cents.
    tolerance = 1e-8 if params.computed.unit == "ratio" else max(0.01, abs(expected) * 1e-12)
    diff = abs(expected - actual)
    return Verification(
        consistent=params.computed.operation == params.request.operation and diff <= tolerance,
        expected=expected,
        actual=actual,
        abs_difference=diff,
        tolerance=tolerance,
        method="independent closed-form recomputation (plain Python)",
    )


# --------------------------------------------------------------------------- registration


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "finance.calculate",
        description="Run one financial calculation (compound interest, future value, present "
        "value, inflation adjustment, growth rate, or the regular payment for a savings goal or a "
        "loan), selected by `operation`.",
    )(calculate)
    registry.tool(
        "finance.verify",
        description="Recompute a finance.calculate result independently and report whether "
        "both agree within tolerance.",
        kind=ValueKind.VALIDATED,
    )(verify)
