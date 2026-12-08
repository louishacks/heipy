"""More small-company calculations: leasing against a loan, a 12-month cash-flow plan
and the facts of the legal forms (no recommendation).

- Leasing: effective yearly rate implied by the price, the instalments and the residual
  value, and the cost of leasing against buying with a loan; no rule of law involved.
- Cash flow: opening balance plus recurring inflows and outflows, month by month.
- Legal forms: CO art. 552, 568, 594 (partnerships), 620, 621, 629, 632 (AG), 772, 773,
  777, 777c (GmbH) and 931 (commercial register from CHF 100,000 of revenue), checked
  against the CO snapshot of `peritus.law`.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

import numpy_financial as npf
from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.rules import fedlex
from peritus.tools.money import cents, display
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO
from peritus.verify import EXACT, HALF_CENTIME, Tolerance, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 7)
Amount = Annotated[float, Field(ge=0, le=1e12)]


def _money(x: Fraction) -> float:
    return float(cents(Decimal(x.numerator) / Decimal(x.denominator))) if x else 0.0


# --------------------------------------------------------------------------- leasing


class LeasingRequest(BaseModel):
    """A leasing offer, and the loan that would pay for the same asset."""

    model_config = ConfigDict(extra="forbid")
    price: Annotated[float, Field(gt=0, le=1e9)] = Field(description="Cash price of the asset.")
    down_payment: Amount = Field(default=0, description="First, larger instalment.")
    monthly_lease: Annotated[float, Field(gt=0, le=1e8)] = Field(description="Leasing instalment.")
    months: Annotated[int, Field(ge=1, le=120)] = Field(description="Leasing term.")
    residual_value: Amount = Field(
        default=0, description="Residual value in the contract (price to buy it at the end)."
    )
    loan_rate: Annotated[float, Field(ge=0, le=0.5, json_schema_extra=RATIO)] = Field(
        description="Yearly rate of a loan over the same term."
    )
    value_at_end: Amount | None = Field(
        default=None, description="Market value at the end; default: the residual value."
    )

    @model_validator(mode="after")
    def _amounts(self) -> LeasingRequest:
        if self.down_payment >= self.price:
            raise ValueError("down_payment must be below the price")
        return self


class LeasingResult(BaseModel):
    leasing_effective_rate: float = Field(json_schema_extra=RATIO)
    leasing_cost: float = Field(description="Down payment + instalments; the asset is returned.")
    loan_payment: float
    loan_cost: float = Field(
        description="Down payment + loan instalments - value of the asset at the end."
    )
    difference: float = Field(description="leasing_cost - loan_cost (> 0: the loan costs less).")
    cheaper: Literal["loan", "leasing", "equal"]
    result: float = Field(description="Effective yearly leasing rate.", json_schema_extra=RATIO)
    display: str
    assumptions: list[str]


def _annuity(rate: Fraction, n: int) -> Fraction:
    return Fraction(n) if rate == 0 else (1 - (1 + rate) ** -n) / rate


def leasing(params: LeasingRequest) -> LeasingResult:
    r = params
    financed = exact(r.price) - exact(r.down_payment)
    monthly = npf.rate(r.months, -r.monthly_lease, float(financed), -r.residual_value)
    if monthly != monthly or monthly < -0.99:  # NaN: no rate solves the payments
        raise ToolError("No interest rate matches this price, instalment and residual value.")
    i = exact(r.loan_rate) / 12
    loan_payment = financed / _annuity(i, r.months)
    end_value = exact(r.residual_value if r.value_at_end is None else r.value_at_end)
    lease_cost = exact(r.down_payment) + exact(r.monthly_lease) * r.months
    loan_cost = exact(r.down_payment) + loan_payment * r.months - end_value
    diff = lease_cost - loan_cost
    cheaper: Literal["loan", "leasing", "equal"] = (
        "loan" if diff > 0 else "leasing" if diff < 0 else "equal"
    )
    rate = round(float(monthly) * 12, 10)
    return LeasingResult(
        leasing_effective_rate=rate,
        leasing_cost=_money(lease_cost),
        loan_payment=_money(loan_payment),
        loan_cost=_money(loan_cost),
        difference=_money(diff),
        cheaper=cheaper,
        result=rate,
        display=f"Leasing at an effective {rate * 100:.2f} % a year; "
        + (
            f"the {cheaper} costs {display(_money(abs(diff)))} less over {r.months} months"
            if cheaper != "equal"
            else "both cost the same"
        ),
        assumptions=[
            "Effective rate: the monthly rate at which the instalments and the residual value "
            "repay the price minus the down payment, times 12.",
            "Leasing: the asset is returned at the end. Loan: the same down payment, the rest "
            "repaid in equal monthly instalments, and the asset kept with its value at the end.",
            "No discounting, insurance, maintenance, fees or taxes; full casco insurance is "
            "usually required for a leasing.",
        ],
    )


class LeasingVerifyInput(BaseModel):
    request: LeasingRequest
    computed: LeasingResult


def verify_leasing(params: LeasingVerifyInput) -> Verification:
    """The instalments and residual value, discounted at the rate found, give back the
    financed amount; the loan instalment by the closed annuity formula."""
    r, c = params.request, params.computed
    m = c.leasing_effective_rate / 12
    pv = sum(r.monthly_lease / (1 + m) ** k for k in range(1, r.months + 1))
    pv += r.residual_value / (1 + m) ** r.months
    i = r.loan_rate / 12
    pmt = (
        (r.price - r.down_payment) / r.months
        if i == 0
        else (r.price - r.down_payment) * i / (1 - (1 + i) ** -r.months)
    )
    return verification(
        [
            check("financed", r.price - r.down_payment, pv, Tolerance(absolute=0.01)),
            check("loan_payment", pmt, c.loan_payment, Tolerance(absolute=0.006)),
        ],
        "discounted instalments at the effective rate; annuity formula in floats",
    )


# --------------------------------------------------------------------------- cash flow


class CashItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: Annotated[str, Field(min_length=1, max_length=60)]
    amount: Annotated[float, Field(gt=0, le=1e10)]
    direction: Literal["in", "out"]
    first_month: Annotated[int, Field(ge=1, le=12)] = Field(
        default=1, description="Month of the plan (1 to 12) of the first payment."
    )
    every_months: Literal[1, 2, 3, 4, 6, 12] = Field(
        default=1, description="1 monthly, 3 quarterly, 6 half-yearly, 12 once."
    )


class CashFlowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: dt.date = Field(description="First month of the plan (any day of it).")
    opening_balance: Annotated[float, Field(ge=-1e10, le=1e10)]
    items: Annotated[list[CashItem], Field(min_length=1, max_length=60)]


class CashMonth(BaseModel):
    month: str
    inflows: float
    outflows: float
    net: float
    closing: float


class CashFlowResult(BaseModel):
    months: list[CashMonth]
    total_inflows: float
    total_outflows: float
    closing_balance: float
    lowest_balance: float
    lowest_month: str
    negative_months: list[str]
    result: float = Field(description="Closing balance after 12 months.")
    display: str
    assumptions: list[str]


def _label(start: dt.date, offset: int) -> str:
    y, m = divmod(start.month - 1 + offset, 12)
    return f"{start.year + y}-{m + 1:02d}"


def cash_flow(params: CashFlowRequest) -> CashFlowResult:
    balance, rows = exact(params.opening_balance), []
    total_in = total_out = Fraction(0)
    for k in range(1, 13):
        inflow = outflow = Fraction(0)
        for item in params.items:
            if k >= item.first_month and (k - item.first_month) % item.every_months == 0:
                if item.direction == "in":
                    inflow += exact(item.amount)
                else:
                    outflow += exact(item.amount)
        balance += inflow - outflow
        total_in += inflow
        total_out += outflow
        rows.append(
            CashMonth(
                month=_label(params.start, k - 1),
                inflows=_money(inflow),
                outflows=_money(outflow),
                net=_money(inflow - outflow),
                closing=_money(balance),
            )
        )
    low = min(rows, key=lambda r: r.closing)
    negative = [r.month for r in rows if r.closing < 0]
    return CashFlowResult(
        months=rows,
        total_inflows=_money(total_in),
        total_outflows=_money(total_out),
        closing_balance=_money(balance),
        lowest_balance=low.closing,
        lowest_month=low.month,
        negative_months=negative,
        result=_money(balance),
        display=f"Balance after 12 months {display(_money(balance))}; lowest "
        f"{display(low.closing)} in {low.month}"
        + (f"; negative in {len(negative)} month(s)" if negative else ""),
        assumptions=[
            "Payments fall in the month given and repeat at the interval given; amounts "
            "are the person's estimates.",
            "No interest, taxes or VAT added unless entered as items.",
        ],
    )


class CashFlowVerifyInput(BaseModel):
    request: CashFlowRequest
    computed: CashFlowResult


def verify_cash_flow(params: CashFlowVerifyInput) -> Verification:
    """Each item counted once: number of payments in 12 months times its amount."""
    r, c = params.request, params.computed
    total_in = total_out = Fraction(0)
    for item in r.items:
        count = (12 - item.first_month) // item.every_months + 1
        if item.direction == "in":
            total_in += exact(item.amount) * count
        else:
            total_out += exact(item.amount) * count
    closing = exact(r.opening_balance) + total_in - total_out
    return verification(
        [
            check("total_inflows", total_in, c.total_inflows, HALF_CENTIME),
            check("total_outflows", total_out, c.total_outflows, HALF_CENTIME),
            check("closing_balance", closing, c.closing_balance, HALF_CENTIME),
        ],
        "payments counted per item over 12 months",
    )


# --------------------------------------------------------------------------- legal forms

LAW = fedlex(
    "27/317_321_377",
    "SR 220",
    "CO art. 552, 568, 594 (partnerships), 620, 621, 629, 632 (AG), 772, 773, 777, 777c "
    "(GmbH), 931 (commercial register)",
    CHECKED_ON,
)
Form = Literal["sole_proprietorship", "general_partnership", "gmbh", "ag"]


class FormFacts(BaseModel):
    form: Form
    possible: bool
    why_not: str | None
    minimum_capital: int
    paid_in_at_founding: int
    liability: str
    commercial_register: Literal["required", "voluntary"]
    public_deed: bool
    profit_taxed: str
    articles: list[str]


class LegalFormRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    founders: Annotated[int, Field(ge=1, le=1000)] = Field(description="Number of founders.")
    revenue: Amount = Field(default=0, description="Expected yearly revenue.")
    capital: Amount = Field(default=0, description="Money the founders can put in.")


class LegalFormResult(BaseModel):
    forms: list[FormFacts]
    possible_forms: list[Form]
    result: int = Field(description="Number of forms possible with these figures.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def legal_forms(params: LegalFormRequest) -> LegalFormResult:
    p = params
    register_sole = "required" if p.revenue >= 100_000 else "voluntary"
    facts = [
        FormFacts(
            form="sole_proprietorship",
            possible=p.founders == 1,
            why_not=None if p.founders == 1 else "only one natural person",
            minimum_capital=0, paid_in_at_founding=0,
            liability="the owner, with all personal assets",
            commercial_register=register_sole,  # type: ignore[arg-type]
            public_deed=False,
            profit_taxed="as the owner's income, with AHV contributions as self-employed",
            articles=["931"],
        ),
        FormFacts(
            form="general_partnership",
            possible=p.founders >= 2,
            why_not=None if p.founders >= 2 else "at least two natural persons",
            minimum_capital=0, paid_in_at_founding=0,
            liability="the partners, jointly and with all personal assets, after the firm",
            commercial_register="required",
            public_deed=False,
            profit_taxed="as the partners' income, with AHV contributions as self-employed",
            articles=["552", "568"],
        ),
        FormFacts(
            form="gmbh",
            possible=p.capital >= 20_000,
            why_not=None if p.capital >= 20_000 else "CHF 20,000 of capital, fully paid in",
            minimum_capital=20_000, paid_in_at_founding=20_000,
            liability="the company's assets only",
            commercial_register="required",
            public_deed=True,
            profit_taxed="profit taxed in the company, distributions again at the partners",
            articles=["772", "773", "777", "777c"],
        ),
        FormFacts(
            form="ag",
            possible=p.capital >= 50_000,
            why_not=None if p.capital >= 50_000 else "CHF 100,000 of capital, at least "
            "CHF 50,000 paid in",
            minimum_capital=100_000, paid_in_at_founding=50_000,
            liability="the company's assets only",
            commercial_register="required",
            public_deed=True,
            profit_taxed="profit taxed in the company, dividends again at the shareholders",
            articles=["620", "621", "629", "632"],
        ),
    ]  # fmt: skip
    possible = [f.form for f in facts if f.possible]
    return LegalFormResult(
        forms=facts,
        possible_forms=possible,
        result=len(possible),
        display=f"{len(possible)} of 4 forms possible: " + ", ".join(possible),
        assumptions=[
            "Facts of the law only, no recommendation: the choice depends on taxes, social "
            "insurance, financing and succession, to be discussed with a fiduciary.",
            "Founding a GmbH or AG also costs notary and register fees, not included.",
            "Limited partnerships, cooperatives and associations are not covered.",
        ],
        sources=[LAW],
    )


class LegalFormVerifyInput(BaseModel):
    request: LegalFormRequest
    computed: LegalFormResult


def verify_legal_forms(params: LegalFormVerifyInput) -> Verification:
    r, c = params.request, params.computed
    expected = (r.founders == 1) + (r.founders >= 2) + (r.capital >= 20_000) + (r.capital >= 50_000)
    return verification(
        [check("possible_forms", expected, c.result, EXACT)],
        "conditions of the four forms counted again",
    )  # fmt: skip


# --------------------------------------------------------------------------- registration


def register(registry: ToolRegistry) -> None:
    tool, v = registry.tool, ValueKind.VALIDATED
    tool("sme.leasing", description="Effective leasing rate and leasing against a loan.")(leasing)
    tool("sme.cash_flow", description="12-month cash-flow plan from recurring items.")(cash_flow)
    tool("sme.legal_forms", description="Facts of the Swiss legal forms for a founding.")(
        legal_forms
    )
    tool("sme.verify_leasing", description="Recompute a leasing comparison.", kind=v)(
        verify_leasing
    )
    tool("sme.verify_cash_flow", description="Recount a cash-flow plan.", kind=v)(verify_cash_flow)
    tool("sme.verify_legal_forms", description="Recount the possible forms.", kind=v)(
        verify_legal_forms
    )
