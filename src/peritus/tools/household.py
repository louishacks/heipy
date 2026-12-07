"""Household decisions with Swiss rules: mortgage affordability, LAMal deductible choice,
pillar 3a tax saving and the monthly cost of a car.

Every rule is pinned with its source and every input that is a convention rather than law
(imputed mortgage rate, running costs, one-third rule) can be changed by the person.

- Mortgage: Swiss Bankers Association minimum requirements (recognised by FINMA): the loan
  above two thirds of the value is amortised within 15 years; at least 10 % equity not
  from the pension fund. Bank practice: 20 % equity, 5 % imputed interest, 1 % running
  costs, costs at most one third of gross income.
- LAMal: OAMal art. 93 (adult deductibles 300 to 2,500; children 0 to 600) and art. 103
  (10 % co-payment up to CHF 700 a year for adults, 350 for children).
- Pillar 3a: OPP 3 art. 7: with a pension fund, up to 8 % of the BVG upper limit; without,
  20 % of earned income up to 40 % of that limit (7,258 / 36,288 in 2025-2026; 7,373 /
  36,864 in 2027).
- Rent or buy: yearly cost of owning (mortgage interest at the actual rate, maintenance,
  lost return on the equity, purchase costs) minus the change in value, against the rent;
  a user cost comparison, no rule of law involved.
- Car: straight-line depreciation, energy, fixed costs, optional interest on the average
  capital (method of car-cost calculators); no rule of law involved.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.rules import Period, RuleTable, fedlex
from peritus.tools.money import cents, display
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO
from peritus.verify import HALF_CENTIME, Tolerance, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 7)
Amount = Annotated[float, Field(ge=0, le=1e9)]
Ratio = Annotated[float, Field(ge=0, le=1, json_schema_extra=RATIO)]


def _f(x: Fraction) -> float:
    return float(x)


def _money(x: Fraction) -> float:
    """Rounded to the centime."""
    return float(cents(Decimal(x.numerator) / Decimal(x.denominator))) if x else 0.0


SBA = Source(
    url="https://www.swissbanking.ch/en/topics/regulation-and-compliance/self-regulation",
    institution="Swiss Bankers Association",
    title="Guidelines on minimum requirements for mortgage financing (recognised by FINMA): "
    "10 % equity not from the pension fund, amortisation to two thirds within 15 years",
    retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
)
OAMAL = fedlex(
    "1995/3867_3867_3867",
    "SR 832.102",
    "OAMal art. 93 (deductibles) and 103 (10 % co-payment, maximum CHF 700 / 350)",
    CHECKED_ON,
)
OPP3 = fedlex("1985/1778_1778_1778", "SR 831.461.3", "OPP 3 art. 7 (pillar 3a limits)", CHECKED_ON)
LIMITS_2027 = Source(
    url="https://www.admin.ch/fr/newnsb/BqB41FVYi5FB",
    institution="Federal Council",
    title="Press release 2026-10-02: pillar 3a limits 7,373 / 36,864 from 2027-01-01",
    retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
    period="2027",
)


# --------------------------------------------------------------------------- mortgage


class MortgageRequest(BaseModel):
    """A home price (optional), the equity and the gross household income."""

    model_config = ConfigDict(extra="forbid")
    price: Annotated[float, Field(gt=0, le=1e9)] | None = Field(
        default=None, description="Purchase price; without it, the maximum price is computed."
    )
    equity: Amount = Field(description="Own funds available.")
    gross_income: Annotated[float, Field(gt=0, le=1e8)] = Field(
        description="Gross yearly household income."
    )
    imputed_rate: Ratio = Field(default=0.05, description="Imputed interest rate (practice 5 %).")
    running_cost_rate: Ratio = Field(
        default=0.01, description="Maintenance and running costs, share of the price a year."
    )
    max_burden: Ratio = Field(
        default=1 / 3, description="Highest share of gross income (one third)."
    )
    amortisation_years: Annotated[int, Field(ge=1, le=40)] = Field(
        default=15, description="Years to bring the loan down to two thirds of the value."
    )
    min_equity_ratio: Ratio = Field(default=0.2, description="Equity share required (20 %).")


class MortgageResult(BaseModel):
    price: float | None
    loan: float | None
    loan_to_value: float | None = Field(json_schema_extra=RATIO)
    interest: float | None
    amortisation: float | None
    running_costs: float | None
    yearly_costs: float | None
    burden_ratio: float | None = Field(json_schema_extra=RATIO)
    equity_ok: bool | None
    affordable: bool | None
    max_price: float = Field(description="Highest price the equity and the income allow.")
    max_price_limited_by: Literal["income", "equity"]
    result: float = Field(description="burden_ratio when a price is given, else max_price.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _costs(req: MortgageRequest, price: Fraction) -> tuple[Fraction, Fraction, Fraction]:
    equity = exact(req.equity)
    loan = max(price - equity, Fraction(0))
    interest = loan * exact(req.imputed_rate)
    amort = max(loan - price * 2 / 3, Fraction(0)) / req.amortisation_years
    running = price * exact(req.running_cost_rate)
    return interest, amort, running


def max_price(req: MortgageRequest) -> tuple[Fraction, str]:
    """Solve costs(P) = income x burden on the two linear pieces (loan below or above two
    thirds of the value), then apply the equity limit."""
    budget = exact(req.gross_income) * exact(req.max_burden)
    e, r, c, n = (
        exact(req.equity),
        exact(req.imputed_rate),
        exact(req.running_cost_rate),
        req.amortisation_years,
    )
    if r + c == 0:
        raise ToolError("Imputed rate and running costs cannot both be zero.")
    p = (budget + r * e) / (r + c)  # no amortisation: loan <= 2/3 P, i.e. P <= 3 E
    if p > 3 * e:
        p = (budget + r * e + e / n) / (r + c + Fraction(1, 3 * n))
    cap = e / exact(req.min_equity_ratio) if req.min_equity_ratio else p
    return (p, "income") if p <= cap else (cap, "equity")


def mortgage(params: MortgageRequest) -> MortgageResult:
    req = params
    best, limit = max_price(req)
    notes = [
        f"Bank practice: imputed interest {req.imputed_rate * 100:g} %, running costs "
        f"{req.running_cost_rate * 100:g} % of the price, costs at most "
        f"{req.max_burden * 100:.1f} % of gross income, equity at least "
        f"{req.min_equity_ratio * 100:g} %; the loan above two thirds of the value is "
        f"amortised within {req.amortisation_years} years (Swiss Bankers Association).",
        "At least 10 % of the price must be equity not taken from the pension fund. Banks "
        "differ; actual mortgage rates are usually lower than the imputed rate.",
        "Notary, land registry fees and transfer tax are not included.",
    ]
    if req.price is None:
        return MortgageResult(
            price=None, loan=None, loan_to_value=None, interest=None, amortisation=None,
            running_costs=None, yearly_costs=None, burden_ratio=None, equity_ok=None,
            affordable=None, max_price=_money(best), max_price_limited_by=limit,  # type: ignore[arg-type]
            result=_money(best), display=f"Maximum price {display(_money(best))}",
            assumptions=notes, sources=[SBA],
        )  # fmt: skip
    price = exact(req.price)
    interest, amort, running = _costs(req, price)
    total = interest + amort + running
    burden = total / exact(req.gross_income)
    equity_ok = exact(req.equity) >= price * exact(req.min_equity_ratio)
    affordable = equity_ok and burden <= exact(req.max_burden)
    if not equity_ok:
        notes.append("Equity below the required share of the price.")
    loan = max(price - exact(req.equity), Fraction(0))
    return MortgageResult(
        price=req.price,
        loan=_money(loan),
        loan_to_value=_f(loan / price),
        interest=_money(interest),
        amortisation=_money(amort),
        running_costs=_money(running),
        yearly_costs=_money(total),
        burden_ratio=_f(burden),
        equity_ok=equity_ok,
        affordable=affordable,
        max_price=_money(best),
        max_price_limited_by=limit,  # type: ignore[arg-type]
        result=_f(burden),
        display=f"Costs {display(_money(total))} a year = {float(burden) * 100:.1f} % of income "
        f"({'affordable' if affordable else 'not affordable'} by these rules)",
        assumptions=notes,
        sources=[SBA],
    )


class MortgageVerifyInput(BaseModel):
    request: MortgageRequest
    computed: MortgageResult


def verify_mortgage(params: MortgageVerifyInput) -> Verification:
    """Plug the maximum price back into the costs; recompute the burden from the loan."""
    req, c = params.request, params.computed
    p = exact(c.max_price)
    interest, amort, running = _costs(req, p)
    budget = exact(req.gross_income) * exact(req.max_burden)
    checks = []
    if c.max_price_limited_by == "income":
        checks.append(
            check(
                "costs at max_price", budget, interest + amort + running, Tolerance(absolute=0.01)
            )
        )
    else:
        checks.append(
            check(
                "equity at max_price",
                exact(req.equity),
                p * exact(req.min_equity_ratio),
                Tolerance(absolute=0.01),
            )
        )
    if req.price is not None and c.burden_ratio is not None:
        price = exact(req.price)
        loan = max(price - exact(req.equity), Fraction(0))
        first = min(loan, price * 2 / 3)
        second = loan - first
        costs = (first + second) * exact(req.imputed_rate) + second / req.amortisation_years
        costs += price * exact(req.running_cost_rate)
        checks.append(
            check(
                "burden_ratio",
                costs / exact(req.gross_income),
                c.burden_ratio,
                Tolerance(absolute=1e-9),
            )
        )
    return verification(checks, "maximum price substituted back; burden from the two ranks")


# --------------------------------------------------------------------------- LAMal

ADULT_DEDUCTIBLES = (300, 500, 1000, 1500, 2000, 2500)
CHILD_DEDUCTIBLES = (0, 100, 200, 300, 400, 500, 600)


class Option(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deductible: int
    premium: Annotated[float, Field(gt=0, le=1e5)]


class LamalRequest(BaseModel):
    """Premiums for several deductibles (read on priminfo.admin.ch) and expected costs."""

    model_config = ConfigDict(extra="forbid")
    options: Annotated[list[Option], Field(min_length=2, max_length=7)]
    premium_period: Literal["month", "year"] = Field(
        default="year", description="Whether the premiums given are monthly or yearly."
    )
    expected_costs: Amount = Field(default=0, description="Medical costs expected in a year.")
    child: bool = Field(default=False, description="Child under 19 (other limits).")

    @model_validator(mode="after")
    def _allowed(self) -> LamalRequest:
        allowed = CHILD_DEDUCTIBLES if self.child else ADULT_DEDUCTIBLES
        bad = [o.deductible for o in self.options if o.deductible not in allowed]
        if bad:
            raise ValueError(f"deductibles {bad} not allowed; choose among {list(allowed)}")
        if len({o.deductible for o in self.options}) != len(self.options):
            raise ValueError("each deductible only once")
        return self


class OptionCost(BaseModel):
    deductible: int
    yearly_premium: float
    deductible_paid: float
    co_payment: float
    total: float


class LamalResult(BaseModel):
    expected_costs: float
    options: list[OptionCost]
    best_deductible: int
    best_total: float
    break_even_costs: float | None = Field(
        description="Costs from which the lowest deductible becomes the cheaper of the lowest "
        "and the highest one."
    )
    result: float
    display: str
    assumptions: list[str]
    sources: list[Source]


def _cap(child: bool) -> Fraction:
    return Fraction(350 if child else 700)


def lamal_total(premium: Fraction, deductible: int, costs: Fraction, child: bool) -> Fraction:
    d = Fraction(deductible)
    co = min(max(costs - d, Fraction(0)) / 10, _cap(child))
    return premium + min(costs, d) + co


def break_even(
    low: tuple[Fraction, int], high: tuple[Fraction, int], child: bool
) -> Fraction | None:
    """Smallest yearly cost at which the low deductible costs no more than the high one."""

    def diff(c: Fraction) -> Fraction:
        return lamal_total(*low, c, child) - lamal_total(*high, c, child)

    cap = _cap(child) * 10
    points = sorted({Fraction(0), Fraction(low[1]), Fraction(high[1]), low[1] + cap, high[1] + cap})
    if diff(points[0]) <= 0:
        return Fraction(0)
    for a, b in zip(points, points[1:], strict=False):
        da, db = diff(a), diff(b)
        if db <= 0:
            return a + (b - a) * da / (da - db)
    return None


def lamal(params: LamalRequest) -> LamalResult:
    req = params
    factor = 12 if req.premium_period == "month" else 1
    costs = exact(req.expected_costs)
    rows = []
    for o in sorted(req.options, key=lambda o: o.deductible):
        premium = exact(o.premium) * factor
        d = Fraction(o.deductible)
        rows.append(
            OptionCost(
                deductible=o.deductible,
                yearly_premium=_money(premium),
                deductible_paid=_money(min(costs, d)),
                co_payment=_money(min(max(costs - d, Fraction(0)) / 10, _cap(req.child))),
                total=_money(lamal_total(premium, o.deductible, costs, req.child)),
            )
        )
    best = min(rows, key=lambda r: (r.total, -r.deductible))
    lo, hi = (
        min(req.options, key=lambda o: o.deductible),
        max(req.options, key=lambda o: o.deductible),
    )
    even = break_even(
        (exact(lo.premium) * factor, lo.deductible),
        (exact(hi.premium) * factor, hi.deductible),
        req.child,
    )
    notes = [
        f"Yearly cost = premiums + deductible + 10 % co-payment up to CHF "
        f"{int(_cap(req.child))} (OAMal art. 93 and 103), for the costs given.",
        "Premiums are those given (priminfo.admin.ch lists every insurer). Hospital "
        "contribution (CHF 15 a day), dental care and supplementary insurance are not included.",
        "The deductible can be changed for 1 January; a higher deductible means a longer "
        "commitment with some insurers. Not advice: costs vary from year to year.",
    ]
    return LamalResult(
        expected_costs=req.expected_costs,
        options=rows,
        best_deductible=best.deductible,
        best_total=best.total,
        break_even_costs=_money(even) if even is not None else None,
        result=best.total,
        display=f"Cheapest: deductible CHF {best.deductible}, total {display(best.total)} a year",
        assumptions=notes,
        sources=[OAMAL],
    )


class LamalVerifyInput(BaseModel):
    request: LamalRequest
    computed: LamalResult


def verify_lamal(params: LamalVerifyInput) -> Verification:
    """Recompute each total from the out-of-pocket formula written another way, and check
    that at the break-even costs both totals are equal."""
    req, c = params.request, params.computed
    factor = 12 if req.premium_period == "month" else 1
    costs = exact(req.expected_costs)
    checks = []
    for o in req.options:
        own = (
            costs
            if costs <= o.deductible
            else o.deductible + min((costs - o.deductible) / 10, _cap(req.child))
        )
        row = next(r for r in c.options if r.deductible == o.deductible)
        checks.append(
            check(f"total {o.deductible}", exact(o.premium) * factor + own, row.total, HALF_CENTIME)
        )
    if c.break_even_costs is not None:
        lo = min(req.options, key=lambda o: o.deductible)
        hi = max(req.options, key=lambda o: o.deductible)
        x = exact(c.break_even_costs)
        checks.append(check(
            "equal at break-even",
            lamal_total(exact(lo.premium) * factor, lo.deductible, x, req.child),
            float(lamal_total(exact(hi.premium) * factor, hi.deductible, x, req.child)),
            Tolerance(absolute=0.01),
        ))  # fmt: skip
    return verification(checks, "out-of-pocket recomputed; totals equal at break-even")


# --------------------------------------------------------------------------- pillar 3a

PILLAR_3A = RuleTable(
    "Swiss pillar 3a limits",
    checked_on=CHECKED_ON,
    periods=[
        Period(dt.date(2025, 1, 1), dt.date(2026, 12, 31), (Fraction(7258), Fraction(36288)), [OPP3]),
        Period(dt.date(2027, 1, 1), dt.date(2027, 12, 31), (Fraction(7373), Fraction(36864)), [OPP3, LIMITS_2027]),
    ],
)  # fmt: skip


class Pillar3aRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: int | None = Field(default=None, description="Tax year; default: this year.")
    has_pension_fund: bool = Field(default=True, description="Insured in a pension fund (BVG).")
    earned_income: Amount | None = Field(
        default=None, description="Net earned income, needed without a pension fund."
    )
    contribution: Amount | None = Field(default=None, description="Amount paid; default: maximum.")
    marginal_tax_rate: Ratio = Field(
        description="Marginal rate of federal, cantonal and communal income tax together."
    )


class Pillar3aResult(BaseModel):
    year: int
    max_deduction: float
    deductible_amount: float
    tax_saving: float
    result: float
    display: str
    assumptions: list[str]
    sources: list[Source]


def pillar3a(params: Pillar3aRequest) -> Pillar3aResult:
    req = params
    year = req.year or dt.date.today().year
    rule = PILLAR_3A.for_year(year)
    small, large = rule.value
    notes = list(rule.notes)
    if req.has_pension_fund:
        limit = small
        notes.append(f"With a pension fund: at most {display(float(small))} in {year}.")
    else:
        if req.earned_income is None:
            raise ToolError("Without a pension fund the limit is 20 % of earned income: give it.")
        limit = min(exact(req.earned_income) / 5, large)
        notes.append(
            f"Without a pension fund: 20 % of earned income, at most {display(float(large))} "
            f"in {year}."
        )
    paid = limit if req.contribution is None else min(exact(req.contribution), limit)
    saving = paid * exact(req.marginal_tax_rate)
    notes.append(
        "Saving = deduction x the marginal tax rate given; the real saving depends on the "
        "canton, the commune and the whole tax return. Withdrawals are taxed separately at a "
        "reduced rate. Not tax advice."
    )
    return Pillar3aResult(
        year=year,
        max_deduction=_money(limit),
        deductible_amount=_money(paid),
        tax_saving=_money(saving),
        result=_money(saving),
        display=f"Tax saving about {display(_money(saving))} on {display(_money(paid))}",
        assumptions=notes,
        sources=rule.sources,
    )


class Pillar3aVerifyInput(BaseModel):
    request: Pillar3aRequest
    computed: Pillar3aResult


def verify_pillar3a(params: Pillar3aVerifyInput) -> Verification:
    """Recompute from the BVG upper limit: 8 % (with a pension fund) or 40 % of it."""
    req, c = params.request, params.computed
    upper = {2025: 90720, 2026: 90720, 2027: 92160}.get(c.year)
    if upper is None:
        return verification([], "no BVG upper limit pinned for this year")
    limit = Fraction(upper) * Fraction(8, 100)
    if not req.has_pension_fund:
        limit = min(exact(req.earned_income or 0) / 5, Fraction(upper) * Fraction(40, 100))
    paid = limit if req.contribution is None else min(exact(req.contribution), limit)
    return verification(
        [
            check("max_deduction", limit, c.max_deduction, Tolerance(absolute=1)),
            check(
                "tax_saving",
                paid * exact(req.marginal_tax_rate),
                c.tax_saving,
                Tolerance(absolute=0.5),
            ),
        ],
        "limits recomputed from the BVG upper limit (OPP 3 art. 7), rounded to the franc",
    )


# --------------------------------------------------------------------------- rent or buy


class RentBuyRequest(BaseModel):
    """Owning a home against renting a similar one over a number of years."""

    model_config = ConfigDict(extra="forbid")
    price: Annotated[float, Field(gt=0, le=1e9)] = Field(description="Purchase price.")
    equity: Amount = Field(description="Own funds put into the purchase.")
    monthly_rent: Annotated[float, Field(gt=0, le=1e6)] = Field(
        description="Rent of a comparable home, per month."
    )
    years: Annotated[int, Field(ge=1, le=50)] = Field(default=10, description="Horizon.")
    mortgage_rate: Ratio = Field(description="Actual mortgage interest rate a year.")
    maintenance_rate: Ratio = Field(
        default=0.01, description="Maintenance and running costs, share of the price a year."
    )
    return_on_equity: Ratio = Field(
        default=0.0, description="Return the equity would earn if not invested in the home."
    )
    price_growth: Annotated[float, Field(ge=-0.2, le=0.2, json_schema_extra=RATIO)] = Field(
        default=0.0, description="Yearly change in the home's value."
    )
    rent_growth: Annotated[float, Field(ge=-0.2, le=0.2, json_schema_extra=RATIO)] = Field(
        default=0.0, description="Yearly change in the rent."
    )
    purchase_costs: Amount = Field(
        default=0, description="Notary, land registry and transfer tax, paid once."
    )

    @model_validator(mode="after")
    def _equity(self) -> RentBuyRequest:
        if self.equity > self.price:
            raise ValueError("equity above the price")
        return self


class RentBuyYear(BaseModel):
    year: int
    owning: float
    renting: float


class RentBuyResult(BaseModel):
    loan: float
    owning_first_year: float = Field(description="Interest, maintenance and lost return.")
    renting_first_year: float
    owning_total: float = Field(
        description="All owning costs over the horizon, plus purchase costs, minus the "
        "change in value."
    )
    renting_total: float
    value_change: float
    difference: float = Field(description="renting_total - owning_total (> 0: buying costs less).")
    cheaper: Literal["buy", "rent", "equal"]
    result: float
    yearly: list[RentBuyYear]
    display: str
    assumptions: list[str]


def rent_or_buy(params: RentBuyRequest) -> RentBuyResult:
    r = params
    price, equity = exact(r.price), exact(r.equity)
    loan = price - equity
    owning_year = (
        loan * exact(r.mortgage_rate)
        + price * exact(r.maintenance_rate)
        + equity * exact(r.return_on_equity)
    )
    rent = exact(r.monthly_rent) * 12
    yearly: list[RentBuyYear] = []
    owning_sum, renting_sum = Fraction(0), Fraction(0)
    for year in range(1, r.years + 1):
        owning_sum += owning_year
        renting_sum += rent
        yearly.append(RentBuyYear(year=year, owning=_money(owning_year), renting=_money(rent)))
        rent *= 1 + exact(r.rent_growth)
    value_change = price * ((1 + exact(r.price_growth)) ** r.years - 1)
    owning_total = owning_sum + exact(r.purchase_costs) - value_change
    diff = renting_sum - owning_total
    cheaper: Literal["buy", "rent", "equal"] = (
        "buy" if diff > 0 else "rent" if diff < 0 else "equal"
    )
    words = {"buy": "Buying costs", "rent": "Renting costs", "equal": "Both cost"}[cheaper]
    notes = [
        "The loan stays constant (no amortisation): amortisation is saving, not a cost.",
        "Owning costs a year: mortgage interest at the rate given, maintenance as a share of "
        "the price, and the return the equity would have earned elsewhere.",
        "The change in the home's value is counted at the end of the horizon; selling costs, "
        "property gains tax, imputed rental value and other taxes are not included.",
        "Rates are assumptions given or defaulted, not forecasts.",
    ]
    return RentBuyResult(
        loan=_money(loan),
        owning_first_year=_money(owning_year),
        renting_first_year=_money(exact(r.monthly_rent) * 12),
        owning_total=_money(owning_total),
        renting_total=_money(renting_sum),
        value_change=_money(value_change),
        difference=_money(diff),
        cheaper=cheaper,
        result=_money(diff),
        yearly=yearly,
        display=f"{words} {display(_money(abs(diff)))} less over {r.years} years"
        if cheaper != "equal"
        else f"{words} the same over {r.years} years",
        assumptions=notes,
    )


class RentBuyVerifyInput(BaseModel):
    request: RentBuyRequest
    computed: RentBuyResult


def verify_rent_or_buy(params: RentBuyVerifyInput) -> Verification:
    """Closed forms: rent as a geometric series, owning costs as a constant times years."""
    r, c = params.request, params.computed
    n, g = r.years, exact(r.rent_growth)
    series = Fraction(n) if g == 0 else ((1 + g) ** n - 1) / g
    renting = exact(r.monthly_rent) * 12 * series
    owning = (
        (exact(r.price) - exact(r.equity)) * exact(r.mortgage_rate) * n
        + exact(r.price) * exact(r.maintenance_rate) * n
        + exact(r.equity) * exact(r.return_on_equity) * n
        + exact(r.purchase_costs)
        - exact(r.price) * ((1 + exact(r.price_growth)) ** n - 1)
    )
    return verification(
        [
            check("renting_total", renting, c.renting_total, HALF_CENTIME),
            check("owning_total", owning, c.owning_total, HALF_CENTIME),
            check("difference", renting - owning, c.difference, Tolerance(absolute=0.01)),
        ],
        "closed-form totals (geometric series for the rent)",
    )


# --------------------------------------------------------------------------- car


class CarRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purchase_price: Annotated[float, Field(gt=0, le=1e7)]
    resale_value: Amount = Field(default=0, description="Expected value when sold.")
    years: Annotated[float, Field(gt=0, le=30)] = Field(description="Years of use.")
    km_per_year: Annotated[float, Field(ge=0, le=200000)]
    consumption_per_100km: Annotated[float, Field(ge=0, le=100)] = Field(
        description="Litres (or kWh) per 100 km."
    )
    energy_price: Annotated[float, Field(ge=0, le=20)] = Field(
        description="Price per litre (or kWh) in CHF."
    )
    insurance_per_year: Amount = 0
    tax_per_year: Amount = 0
    maintenance_per_year: Amount = Field(default=0, description="Service, tyres, repairs.")
    other_per_year: Amount = Field(default=0, description="Parking, vignette, cleaning...")
    interest_rate: Ratio | None = Field(
        default=None, description="Interest on the average capital (loan or lost return)."
    )

    @model_validator(mode="after")
    def _resale(self) -> CarRequest:
        if self.resale_value > self.purchase_price:
            raise ValueError("resale_value above purchase_price")
        return self


class CarResult(BaseModel):
    depreciation_per_year: float
    energy_per_year: float
    fixed_per_year: float
    interest_per_year: float
    yearly_cost: float
    monthly_cost: float
    cost_per_km: float | None
    result: float
    display: str
    assumptions: list[str]


def _car_parts(r: CarRequest) -> tuple[Fraction, Fraction, Fraction, Fraction]:
    dep = (exact(r.purchase_price) - exact(r.resale_value)) / exact(r.years)
    energy = exact(r.km_per_year) * exact(r.consumption_per_100km) / 100 * exact(r.energy_price)
    fixed = sum(
        (
            exact(x)
            for x in (
                r.insurance_per_year,
                r.tax_per_year,
                r.maintenance_per_year,
                r.other_per_year,
            )
        ),
        Fraction(0),
    )
    interest = (
        (exact(r.purchase_price) + exact(r.resale_value)) / 2 * exact(r.interest_rate)
        if r.interest_rate is not None
        else Fraction(0)
    )
    return dep, energy, fixed, interest


def car(params: CarRequest) -> CarResult:
    dep, energy, fixed, interest = _car_parts(params)
    yearly = dep + energy + fixed + interest
    monthly = yearly / 12
    notes = [
        "Depreciation spread evenly over the years of use; energy from the consumption and "
        "price given; insurance, tax, maintenance and other costs as given.",
    ]
    notes.append(
        "Interest on the average capital included."
        if params.interest_rate is not None
        else "No interest on the capital (give a rate for a loan or the lost return)."
    )
    return CarResult(
        depreciation_per_year=_money(dep),
        energy_per_year=_money(energy),
        fixed_per_year=_money(fixed),
        interest_per_year=_money(interest),
        yearly_cost=_money(yearly),
        monthly_cost=_money(monthly),
        cost_per_km=_money(yearly / exact(params.km_per_year)) if params.km_per_year else None,
        result=_money(monthly),
        display=f"{display(_money(monthly))} a month",
        assumptions=notes,
    )


class CarVerifyInput(BaseModel):
    request: CarRequest
    computed: CarResult


def verify_car(params: CarVerifyInput) -> Verification:
    """Total cost of ownership over the whole period, divided by its months."""
    r, c = params.request, params.computed
    months = exact(r.years) * 12
    total = exact(r.purchase_price) - exact(r.resale_value)
    total += (
        exact(r.km_per_year)
        * exact(r.years)
        * exact(r.consumption_per_100km)
        * exact(r.energy_price)
        / 100
    )
    total += (
        exact(r.insurance_per_year)
        + exact(r.tax_per_year)
        + exact(r.maintenance_per_year)
        + exact(r.other_per_year)
    ) * exact(r.years)
    if r.interest_rate is not None:
        total += (
            (exact(r.purchase_price) + exact(r.resale_value))
            / 2
            * exact(r.interest_rate)
            * exact(r.years)
        )
    return verification(
        [check("monthly_cost", total / months, c.monthly_cost, HALF_CENTIME)],
        "whole-period cost of ownership / months",
    )  # fmt: skip


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "household.mortgage",
        description="Swiss mortgage affordability: yearly "
        "costs, burden on income, maximum price (bank practice and SBA rules).",
    )(mortgage)
    registry.tool(
        "household.verify_mortgage",
        description="Recompute a mortgage result.",
        kind=ValueKind.VALIDATED,
    )(verify_mortgage)
    registry.tool(
        "household.lamal",
        description="Compare LAMal deductibles: yearly premiums, "
        "deductible and co-payment for expected costs, break-even.",
    )(lamal)
    registry.tool(
        "household.verify_lamal",
        description="Recompute a LAMal comparison.",
        kind=ValueKind.VALIDATED,
    )(verify_lamal)
    registry.tool(
        "household.pillar3a",
        description="Pillar 3a maximum deduction of the year "
        "and the tax saving at a given marginal rate.",
    )(pillar3a)
    registry.tool(
        "household.verify_pillar3a",
        description="Recompute a pillar 3a result.",
        kind=ValueKind.VALIDATED,
    )(verify_pillar3a)
    registry.tool(
        "household.car",
        description="Monthly cost of owning a car: depreciation, "
        "energy, insurance, tax, maintenance, interest.",
    )(car)
    registry.tool(
        "household.rent_or_buy",
        description="Compare owning a home with renting over a horizon: "
        "interest, maintenance, lost return, value change against the rent.",
    )(rent_or_buy)
    registry.tool(
        "household.verify_rent_or_buy",
        description="Recompute a rent-or-buy comparison.",
        kind=ValueKind.VALIDATED,
    )(verify_rent_or_buy)
    registry.tool("household.verify_car", description="Recompute a car cost.",
                  kind=ValueKind.VALIDATED)(verify_car)  # fmt: skip
