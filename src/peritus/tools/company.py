"""Company-level checks of an accounting firm: interest on shareholder loans (ESTV safe
harbour), Swiss GAAP FER size criteria and the payroll reconciliation with the AHV
declaration.

- Interest: ESTV circular 2-218-DV-2026 of 29 January 2026 (checked 2026-12-08 on
  estv.admin.ch). Loans to shareholders: at least 3/4 % when financed from equity; when
  financed from debt, own cost plus 1/2 % up to CHF 10 million and 1/4 % above, at least
  3/4 %. Loans from shareholders, at most: real estate up to 2/3 of the market value 1 1/4 %
  (housing, agriculture) or 1 3/4 % (industry, trade), the rest 2 % or 2 1/2 %; operating
  loans up to CHF 1 million 3 1/2 % (trading, manufacturing) or 3 % (holding, asset
  management), above CHF 1 million 1 1/2 % or 1 1/4 %. A shortfall or an excess is a hidden
  distribution subject to withholding tax of 35 % (VStG art. 4).
- Swiss GAAP FER: an organisation may apply the core FER (Kern-FER) when two of total assets
  CHF 10 million, revenue CHF 20 million and 50 full-time jobs (yearly average) are not
  exceeded in two successive years (fer.ch, checked 2026-12-08); listed companies also apply
  FER 31 and may not keep to the core FER; groups also apply FER 30.
- Payroll reconciliation: wages booked against the wages declared to the AHV fund, and the
  social contributions booked against the declared wages times the pinned rates of
  `tools/payroll.py` (both sides).
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.rules import OFFICIAL_TEXT
from peritus.tools import payroll
from peritus.tools.business import YearFigures
from peritus.tools.money import cents, display
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO
from peritus.verify import EXACT, HALF_CENTIME, Verification, check, exact, verification

CHECKED_ON = dt.datetime(2026, 12, 8, tzinfo=dt.UTC)
ESTV_2026 = Source(
    url="https://www.estv.admin.ch/dam/de/sd-web/xY4pH-Qc2lrL/2-218-DV-2026-d.pdf",
    institution="Swiss Federal Tax Administration (ESTV/AFC)",
    dataset_id="2-218-DV-2026",
    title="Steuerlich anerkannte Zinssätze 2026 für Vorschüsse oder Darlehen in Schweizer "
    "Franken (Rundschreiben vom 29. Januar 2026)",
    retrieved_at=CHECKED_ON,
    period="2026",
    units="% per year",
    licence=OFFICIAL_TEXT,
)
FER = Source(
    url="https://www.fer.ch/das-konzept/groessenkriterien/",
    institution="Stiftung für Fachempfehlungen zur Rechnungslegung (Swiss GAAP FER)",
    title="Grössenkriterien für eine Kern-FER Anwendung",
    retrieved_at=CHECKED_ON,
    units="CHF",
)
Amount = Annotated[float, Field(ge=0, le=1e12)]
Rate = Annotated[float, Field(ge=0, le=1, json_schema_extra=RATIO)]
WITHHOLDING = Fraction(35, 100)


def _money(x: Fraction) -> float:
    return float(cents(Decimal(x.numerator) / Decimal(x.denominator))) if x else 0.0


def _pct(text: str) -> Fraction:
    return Fraction(text) / 100


# --------------------------------------------------------------------------- loan interest

# Circular 2-218-DV-2026: the only year pinned. Each tier: (upper bound or None, rate).
SAFE_HARBOUR: dict[int, dict[str, object]] = {
    2026: {
        "minimum": _pct("0.75"),
        "markup": ((Fraction(10_000_000), _pct("0.5")), (None, _pct("0.25"))),
        "real_estate": {"housing": (_pct("1.25"), _pct("2")),
                        "industry": (_pct("1.75"), _pct("2.5"))},
        "operating": {"trading": ((Fraction(1_000_000), _pct("3.5")), (None, _pct("1.5"))),
                      "holding": ((Fraction(1_000_000), _pct("3")), (None, _pct("1.25")))},
    }
}  # fmt: skip
Tier = tuple[tuple[Fraction | None, Fraction], ...]
Kind = Literal[
    "to_shareholder", "real_estate_housing", "real_estate_industry",
    "operating_trading", "operating_holding",
]  # fmt: skip


class LoanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: int = Field(ge=2000, le=2100, description="Year of the interest.")
    loan: Kind = Field(
        description="to_shareholder: the company lends to a shareholder; the others: a "
        "shareholder lends to the company. real_estate_housing / real_estate_industry: "
        "secured on residential or agricultural / industrial property. operating_holding: an "
        "operating loan to a holding or asset-management company (Holding, holding, "
        "Beteiligungsgesellschaft, società di partecipazione); operating_trading: an "
        "operating loan to any other company (trading, manufacturing, services)."
    )
    amount: Annotated[float, Field(gt=0, le=1e12)]
    financed_by_debt: bool = Field(
        default=False, description="Loan to a shareholder financed with borrowed money."
    )
    own_cost: Rate | None = Field(
        default=None, description="Interest the company pays on its own debt."
    )
    market_value: Amount | None = Field(
        default=None, description="Market value of the property (real estate loans)."
    )
    rate_charged: Rate | None = Field(default=None, description="Interest rate agreed.")
    months: Annotated[int, Field(ge=1, le=12)] = Field(
        default=12, description="Months of the year the loan ran."
    )

    @model_validator(mode="after")
    def _needed(self) -> LoanRequest:
        if self.loan == "to_shareholder" and self.financed_by_debt and self.own_cost is None:
            raise ValueError("a loan financed by debt needs the company's own cost of debt")
        if self.loan.startswith("real_estate") and self.market_value is None:
            raise ValueError("a real estate loan needs the market value of the property")
        return self


class LoanResult(BaseModel):
    limit: Literal["minimum", "maximum"]
    rate: float = Field(json_schema_extra=RATIO, description="Safe harbour rate (blended).")
    interest: float = Field(description="Safe harbour interest for the months given.")
    interest_charged: float | None = None
    hidden_distribution: float | None = Field(
        default=None, description="Shortfall or excess against the safe harbour."
    )
    withholding_tax: float | None = None
    result: float
    display: str
    assumptions: list[str]
    sources: list[Source]


def _tiers(amount: Fraction, tiers: Tier) -> list[tuple[Fraction, Fraction]]:
    """Split the amount into (part, rate) by tier."""
    parts, low = [], Fraction(0)
    for upper, rate in tiers:
        top = amount if upper is None else min(amount, upper)
        if top > low:
            parts.append((top - low, rate))
        if upper is None or amount <= upper:
            break
        low = upper
    return parts


def _table(year: int) -> dict[str, object]:
    if year not in SAFE_HARBOUR:
        raise ToolError(f"Safe harbour rates are pinned for {sorted(SAFE_HARBOUR)} only")
    return SAFE_HARBOUR[year]


def _parts(p: LoanRequest) -> tuple[list[tuple[Fraction, Fraction]], list[str]]:
    t = _table(p.year)
    amount, notes = exact(p.amount), []
    minimum = t["minimum"]
    assert isinstance(minimum, Fraction)
    if p.loan == "to_shareholder":
        if not p.financed_by_debt:
            notes.append("Loan to a shareholder financed from equity: at least 3/4 %.")
            return [(amount, minimum)], notes
        cost = exact(p.own_cost or 0)
        markup = t["markup"]
        assert isinstance(markup, tuple)
        notes.append(
            "Financed from debt: own cost plus 1/2 % up to CHF 10 million, plus 1/4 % "
            "above, at least 3/4 %."
        )
        return [(part, max(cost + m, minimum)) for part, m in _tiers(amount, markup)], notes
    if p.loan.startswith("real_estate"):
        use = p.loan.removeprefix("real_estate_")
        estate = t["real_estate"]
        assert isinstance(estate, dict)
        first, rest = estate[use]
        cap = exact(p.market_value or 0) * Fraction(2, 3)
        notes.append(
            "Real estate loan: the part up to 2/3 of the market value (first mortgage) at the "
            "first rate, the rest at the second."
        )
        notes.append(
            "Debt above 70 % of the market value (land, villas, flats, holiday homes, "
            "factories) or 80 % (other property) may be hidden equity: not checked."
        )
        split = [(min(amount, cap), first), (max(amount - cap, Fraction(0)), rest)]
        return [(part, rate) for part, rate in split if part], notes
    kind = p.loan.removeprefix("operating_")
    operating = t["operating"]
    assert isinstance(operating, dict)
    notes.append(
        "Operating loan: the part up to CHF 1 million at the first rate, the part above at "
        "the second (tiers applied like the real estate loans)."
    )
    notes.append("Loans of all shareholders and related persons are added up for the limits.")
    return _tiers(amount, operating[kind]), notes


def loan_interest(params: LoanRequest) -> LoanResult:
    p = params
    parts, notes = _parts(p)
    share = Fraction(p.months, 12)
    interest = sum((part * rate for part, rate in parts), Fraction(0)) * share
    rate = interest / share / exact(p.amount)
    limit: Literal["minimum", "maximum"] = "minimum" if p.loan == "to_shareholder" else "maximum"
    charged = hidden = tax = None
    if p.rate_charged is not None:
        charged = exact(p.amount) * exact(p.rate_charged) * share
        gap = interest - charged if limit == "minimum" else charged - interest
        hidden = max(gap, Fraction(0))
        tax = hidden * WITHHOLDING
        if hidden:
            notes.append(
                "The difference is a hidden distribution: withholding tax 35 %, declared on "
                "form 102 within 30 days; grossed up to 35/65 if not charged to the shareholder."
            )
    if p.months < 12:
        notes.append(f"Interest for {p.months} of 12 months.")
    shown = f"Safe harbour {limit} {float(rate) * 100:.4g} %: interest {display(_money(interest))}"
    if hidden:
        shown += f"; hidden distribution {display(_money(hidden))}"
    return LoanResult(
        limit=limit,
        rate=float(rate),
        interest=_money(interest),
        interest_charged=_money(charged) if charged is not None else None,
        hidden_distribution=_money(hidden) if hidden is not None else None,
        withholding_tax=_money(tax) if tax is not None else None,
        result=_money(hidden) if hidden is not None else _money(interest),
        display=shown,
        assumptions=notes,
        sources=[ESTV_2026],
    )


class LoanVerifyInput(BaseModel):
    request: LoanRequest
    computed: LoanResult


def verify_loan_interest(params: LoanVerifyInput) -> Verification:
    """Interest recomputed as the full amount at the first rate, corrected by the part above
    each threshold at the rate difference."""
    p, c = params.request, params.computed
    t = _table(p.year)
    a = exact(p.amount)
    if p.loan == "to_shareholder":
        if not p.financed_by_debt:
            yearly = a * 3 / 400
        else:
            cost = exact(p.own_cost or 0)
            low, high = (
                max(cost + Fraction(1, 200), Fraction(3, 400)),
                max(cost + Fraction(1, 400), Fraction(3, 400)),
            )
            yearly = a * low + max(a - 10_000_000, Fraction(0)) * (high - low)
    elif p.loan.startswith("real_estate"):
        first, rest = {"real_estate_housing": (Fraction(5, 400), Fraction(2, 100)),
                       "real_estate_industry": (Fraction(7, 400), Fraction(5, 200))}[p.loan]  # fmt: skip
        cap = exact(p.market_value or 0) * 2 / 3
        yearly = a * first + max(a - cap, Fraction(0)) * (rest - first)
    else:
        first, rest = {"operating_trading": (Fraction(7, 200), Fraction(3, 200)),
                       "operating_holding": (Fraction(3, 100), Fraction(5, 400))}[p.loan]  # fmt: skip
        yearly = a * first + max(a - 1_000_000, Fraction(0)) * (rest - first)
    assert t
    interest = yearly * p.months / 12
    checks = [check("interest", interest, c.interest, HALF_CENTIME)]
    if p.rate_charged is not None:
        charged = a * exact(p.rate_charged) * p.months / 12
        gap = interest - charged if p.loan == "to_shareholder" else charged - interest
        checks.append(check("hidden_distribution", max(gap, Fraction(0)),
                            c.hidden_distribution or 0, HALF_CENTIME))  # fmt: skip
    return verification(checks, "recomputed from the first rate plus the tier differences")


# --------------------------------------------------------------------------- FER size

FER_LIMITS = (10_000_000, 20_000_000, 50)


class FerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    previous_year: YearFigures
    last_year: YearFigures
    listed: bool = Field(default=False, description="Shares listed on a stock exchange.")
    group: bool = Field(default=False, description="Prepares group accounts.")


class FerResult(BaseModel):
    core_fer_allowed: bool
    criteria_exceeded_previous: int
    criteria_exceeded_last: int
    standards: str = Field(description="What the organisation applies.")
    result: int = Field(description="1 core FER allowed, 0 not.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _exceeded(y: YearFigures) -> int:
    figures = (y.balance_sheet_total, y.revenue, y.full_time_jobs)
    return sum(1 for value, limit in zip(figures, FER_LIMITS, strict=True) if value > limit)


def fer_size(params: FerRequest) -> FerResult:
    p = params
    before, last = _exceeded(p.previous_year), _exceeded(p.last_year)
    small = before <= 1 and last <= 1 and not p.listed
    standards = "core FER (framework and FER 1 to 6)" if small else "core FER and the other FER"
    if p.group:
        standards += ", plus FER 30 (group accounts)"
    if p.listed:
        standards += ", plus FER 31 (listed companies)"
    notes = [
        "Core FER allowed when two of total assets CHF 10 m, revenue CHF 20 m and 50 "
        "full-time jobs (yearly average) are not exceeded in two successive years.",
        "Applying Swiss GAAP FER is a choice of the company; the CO accounts stay required.",
    ]
    if p.listed:
        notes.append("Listed companies may not keep to the core FER alone.")
    return FerResult(
        core_fer_allowed=small,
        criteria_exceeded_previous=before,
        criteria_exceeded_last=last,
        standards=standards,
        result=int(small),
        display="Core FER allowed" if small else "Core FER not allowed",
        assumptions=notes,
        sources=[FER],
    )


class FerVerifyInput(BaseModel):
    request: FerRequest
    computed: FerResult


def verify_fer_size(params: FerVerifyInput) -> Verification:
    r, c = params.request, params.computed

    def count(y: YearFigures) -> int:
        return (
            int(y.balance_sheet_total > 10e6) + int(y.revenue > 20e6) + int(y.full_time_jobs > 50)
        )

    small = max(count(r.previous_year), count(r.last_year)) < 2 and not r.listed
    return verification(
        [
            check("criteria_exceeded_last", count(r.last_year), c.criteria_exceeded_last, EXACT),
            check("result", int(small), c.result, EXACT),
        ],
        "criteria counted again with the limits written out",
    )


# --------------------------------------------------------------------------- payroll


class PayrollReconciliationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: int = Field(ge=2025, le=2100)
    booked_wages: Amount = Field(description="Gross wages in the books (accounts 5000...).")
    ahv_wages: Amount = Field(description="AHV wages declared to the compensation fund.")
    alv_wages: Amount | None = Field(
        default=None, description="Wages subject to ALV (each salary up to the ceiling)."
    )
    booked_contributions: Amount | None = Field(
        default=None,
        description="AHV/IV/EO (and ALV) contributions booked, employee and employer sides.",
    )
    tolerance: Amount = 0


class PayrollReconciliationResult(BaseModel):
    wage_difference: float = Field(description="Booked minus declared wages.")
    expected_contributions: float = Field(description="Both sides, from the declared wages.")
    contribution_difference: float | None = Field(
        default=None, description="Booked minus expected contributions."
    )
    rate: float = Field(json_schema_extra=RATIO, description="AHV/IV/EO rate, both sides.")
    differences: int
    result: float = Field(description="Wage difference.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def payroll_reconciliation(params: PayrollReconciliationRequest) -> PayrollReconciliationResult:
    p = params
    rule = payroll.PARAMETERS.at(dt.date(p.year, 1, 1))
    y = rule.value
    rate = 2 * (exact(y.ahv) + exact(y.iv) + exact(y.eo))
    expected = exact(p.ahv_wages) * rate + exact(p.alv_wages or 0) * 2 * exact(y.alv)
    wages = exact(p.booked_wages) - exact(p.ahv_wages)
    contributions = (
        exact(p.booked_contributions) - expected if p.booked_contributions is not None else None
    )
    tolerance = exact(p.tolerance)
    bad = int(abs(wages) > tolerance) + int(
        contributions is not None and abs(contributions) > tolerance
    )
    notes = [
        f"AHV/IV/EO {float(rate) * 100:g} % (both sides) on the declared wages"
        + (f", ALV {float(2 * y.alv) * 100:g} % on the ALV wages." if p.alv_wages else "."),
        "Administrative costs of the fund, family allowance contributions, accident and "
        "pension insurance are not included.",
        "Wages outside the AHV (family allowances, expenses) or booked in another year can "
        "explain a wage difference.",
    ]
    if p.booked_contributions is not None and p.alv_wages is None:
        notes.append("No ALV wages given: ALV contributions are not in the expected amount.")
    shown = f"Wage difference {display(_money(wages))}"
    if contributions is not None:
        shown += f"; contributions difference {display(_money(contributions))}"
    return PayrollReconciliationResult(
        wage_difference=_money(wages),
        expected_contributions=_money(expected),
        contribution_difference=_money(contributions) if contributions is not None else None,
        rate=float(rate),
        differences=bad,
        result=_money(wages),
        display=shown,
        assumptions=notes,
        sources=list(rule.sources)[:1],
    )


class PayrollReconciliationVerifyInput(BaseModel):
    request: PayrollReconciliationRequest
    computed: PayrollReconciliationResult


def verify_payroll_reconciliation(params: PayrollReconciliationVerifyInput) -> Verification:
    """Contributions recomputed rate by rate on each side."""
    r, c = params.request, params.computed
    y = payroll.PARAMETERS.at(dt.date(r.year, 1, 1)).value
    side = exact(r.ahv_wages) * exact(y.ahv) + exact(r.ahv_wages) * exact(y.iv)
    side += exact(r.ahv_wages) * exact(y.eo) + exact(r.alv_wages or 0) * exact(y.alv)
    return verification(
        [
            check("expected_contributions", side + side, c.expected_contributions, HALF_CENTIME),
            check(
                "wage_difference",
                exact(r.booked_wages) - exact(r.ahv_wages),
                c.wage_difference,
                HALF_CENTIME,
            ),
        ],  # fmt: skip
        "contributions recomputed per side and per insurance",
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "company.loan_interest",
        description="ESTV safe harbour interest on shareholder loans and hidden distributions.",
    )(loan_interest)
    registry.tool(
        "company.verify_loan_interest", description="Recompute.", kind=ValueKind.VALIDATED
    )(verify_loan_interest)
    registry.tool("company.fer_size", description="Swiss GAAP FER size criteria (core FER).")(
        fer_size
    )
    registry.tool("company.verify_fer_size", description="Recompute.", kind=ValueKind.VALIDATED)(
        verify_fer_size
    )
    registry.tool(
        "company.payroll_reconciliation",
        description="Wages and social contributions booked against the AHV declaration.",
    )(payroll_reconciliation)
    registry.tool(
        "company.verify_payroll_reconciliation",
        description="Recompute.",
        kind=ValueKind.VALIDATED,
    )(verify_payroll_reconciliation)
