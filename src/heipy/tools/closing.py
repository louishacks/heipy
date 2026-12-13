"""Closing entries and profit allocation of a Swiss company.

- Accruals and deferrals (transitoires, Rechnungsabgrenzung, ratei e risconti): the share of
  an amount that belongs to the other financial year, by days with 30-day months (30/360).
- Delcredere: a flat allowance on receivables at the rates the person gives. The rates the
  tax authorities accept differ by canton (5 % domestic and 10 % foreign in many cantons,
  more in some): they are asked for, never assumed.
- Tax provision: profit before tax times the effective rate the person gives. Heipy does
  not compute profit or capital tax.
- Profit allocation: CO art. 672 (5 % of the profit, after offsetting a loss carried forward,
  to the statutory retained earnings until they reach, with the statutory capital reserve,
  half of the share capital, 20 % for a holding), 675 al. 2 (dividends only from the balance
  sheet profit and reserves made for it); GmbH by analogy (art. 801). Withholding tax: 35 %
  of the gross dividend (LIA art. 13 al. 1 let. a), due 30 days after the claim arises (art.
  16 al. 1 let. c); when the company bears it, the amount paid is net and is grossed up.

Every result gives the booking (debit, credit) with SME chart account groups.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from heipy.errors import ToolError
from heipy.result import Source, ValueKind
from heipy.rules import LenientDate, fedlex
from heipy.tools.business import days_months
from heipy.tools.money import cents, display
from heipy.tools.registry import ToolRegistry
from heipy.units import RATIO
from heipy.verify import HALF_CENTIME, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 8)
CO = fedlex("27/317_321_377", "SR 220", "Code des obligations (CO), art. 671-675, 801", CHECKED_ON)
LIA = fedlex(
    "1966/371_385_384",
    "SR 642.21",
    "Loi fédérale sur l'impôt anticipé (LIA), art. 13, 16",
    CHECKED_ON,
)
Amount = Annotated[float, Field(ge=0, le=1e12)]
Rate = Annotated[float, Field(ge=0, le=1, json_schema_extra=RATIO)]
WITHHOLDING = Fraction(35, 100)


def _money(x: Fraction) -> float:
    return float(cents(Decimal(x.numerator) / Decimal(x.denominator))) if x else 0.0


def _given(x: float | None) -> Fraction:
    """A field the request validator already required."""
    assert x is not None
    return exact(x)


class Entry(BaseModel):
    debit: str
    credit: str
    amount: float


# --------------------------------------------------------------------------- closing entries

Operation = Literal[
    "prepaid_expense", "accrued_expense", "deferred_income", "accrued_income",
    "delcredere", "tax_provision",
]  # fmt: skip

ACCRUALS: dict[str, tuple[str, str, str]] = {
    # operation: (part of the period, debit, credit)
    "prepaid_expense": ("after", "1300 Prepaid expenses and accrued income", "Expense account"),
    "accrued_expense": ("before", "Expense account", "2300 Accrued expenses and deferred income"),
    "deferred_income": ("after", "Revenue account", "2300 Accrued expenses and deferred income"),
    "accrued_income": ("before", "1300 Prepaid expenses and accrued income", "Revenue account"),
}


class ClosingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Operation = Field(
        description="prepaid_expense: an expense paid now, partly for next year; "
        "accrued_expense: an expense of this year paid later (interest the company owes on "
        "a loan, wages, a 13th salary); deferred_income: income received now, partly for "
        "next year; accrued_income: income earned this year, received later; delcredere "
        "(ducroire, Delkredere) on receivables; tax_provision. Expense or income decides, "
        "not the words active or passive."
    )
    amount: Amount | None = Field(
        default=None,
        description="Amount paid or due for the whole period, as stated (rent of CHF 6'000 "
        "for six months -> 6000).",
    )
    principal: Amount | None = Field(
        default=None,
        description="Loan amount, for interest: with interest_rate it replaces `amount` "
        "(interest of the whole period, 30/360).",
    )
    interest_rate: Rate | None = Field(
        default=None, description="Annual interest rate of the loan."
    )
    period_start: LenientDate | None = Field(
        default=None,
        description="First day the amount covers (1 January for an amount of the calendar year).",
    )
    period_end: LenientDate | None = Field(default=None, description="Last day the amount covers.")
    closing_date: LenientDate | None = Field(
        default=None, description="Last day of the financial year."
    )
    receivables_domestic: Amount | None = None
    receivables_foreign: Amount = 0
    rate_domestic: Rate | None = Field(
        default=None, description="Delcredere rate on domestic receivables."
    )
    rate_foreign: Rate | None = Field(
        default=None, description="Delcredere rate on foreign receivables."
    )
    current_allowance: Amount = Field(default=0, description="Delcredere already booked.")
    profit_before_tax: Annotated[float, Field(ge=-1e12, le=1e12)] | None = None
    tax_rate: Rate | None = Field(
        default=None, description="Effective tax rate on the profit before tax."
    )

    @model_validator(mode="after")
    def _needed(self) -> ClosingRequest:
        need: dict[str, tuple[str, ...]] = {
            "delcredere": ("receivables_domestic", "rate_domestic"),
            "tax_provision": ("profit_before_tax", "tax_rate"),
        }
        if (
            self.operation in ACCRUALS
            and self.amount is None
            and self.principal is not None
            and self.interest_rate is not None
            and self.period_start is not None
            and self.period_end is not None
            and self.period_start <= self.period_end
        ):
            days = days_months(self.period_start, self.period_end)
            self.amount = float(exact(self.principal) * exact(self.interest_rate) * days / 360)
        fields = need.get(self.operation, ("amount", "period_start", "period_end", "closing_date"))
        missing = [f for f in fields if getattr(self, f) is None]
        if (
            self.operation == "delcredere"
            and self.receivables_foreign
            and self.rate_foreign is None
        ):
            missing.append("rate_foreign")
        if missing:
            raise ValueError(f"{self.operation} needs {', '.join(missing)}")
        return self


class ClosingResult(BaseModel):
    operation: str
    amount: float = Field(description="Amount of the closing entry.")
    share: float | None = Field(
        default=None, json_schema_extra=RATIO, description="Share of the period on the side booked."
    )
    days: int | None = Field(default=None, description="Days booked (30/360).")
    period_days: int | None = None
    new_allowance: float | None = None
    entry: Entry | None
    result: float
    display: str
    assumptions: list[str]
    sources: list[Source]


def _accrual_share(p: ClosingRequest) -> tuple[Fraction, int, int]:
    start, end, close = p.period_start, p.period_end, p.closing_date
    assert start and end and close
    if end < start:
        raise ToolError("The period ends before it starts")
    if not start <= close < end:
        raise ToolError("The closing date must fall inside the period, before its last day")
    total = days_months(start, end)
    before = days_months(start, close)
    part = "after" if ACCRUALS[p.operation][0] == "after" else "before"
    days = total - before if part == "after" else before
    return Fraction(days, total), days, total


def closing_entry(params: ClosingRequest) -> ClosingResult:
    p, notes = params, []
    if p.operation in ACCRUALS:
        share, days, total = _accrual_share(p)
        amount = _given(p.amount) * share
        side, debit, credit = ACCRUALS[p.operation]
        when = "after" if side == "after" else "up to"
        notes = [
            f"Share of the period {when} the closing date: {days} of {total} days (30-day months).",
            "Reversed at the start of the next financial year.",
        ]
        value = _money(amount)
        return ClosingResult(
            operation=p.operation, amount=value, share=float(share), days=days,
            period_days=total, entry=Entry(debit=debit, credit=credit, amount=value),
            result=value, display=f"{p.operation.replace('_', ' ').capitalize()}: {display(value)}",
            assumptions=notes, sources=[],
        )  # fmt: skip
    if p.operation == "delcredere":
        new = _given(p.receivables_domestic) * exact(p.rate_domestic or 0) + exact(
            p.receivables_foreign
        ) * exact(p.rate_foreign or 0)
        change = new - exact(p.current_allowance)
        value = _money(change)
        entry = None
        if change > 0:
            entry = Entry(debit="3805 Losses on receivables, change in delcredere",
                          credit="1109 Delcredere", amount=value)  # fmt: skip
        elif change < 0:
            entry = Entry(debit="1109 Delcredere",
                          credit="3805 Losses on receivables, change in delcredere", amount=-value)  # fmt: skip
        notes = [
            "Rates given by the person: the flat rates accepted for tax differ by canton.",
            "A positive amount raises the allowance, a negative amount releases part of it.",
        ]
        return ClosingResult(
            operation=p.operation, amount=value, new_allowance=_money(new), entry=entry,
            result=value, display=f"Delcredere {display(_money(new))}, change {display(value)}",
            assumptions=notes, sources=[],
        )  # fmt: skip
    base = _given(p.profit_before_tax)
    tax = max(Fraction(0), base * exact(p.tax_rate or 0))
    value = _money(tax)
    notes = [
        "Effective rate given by the person: Heipy does not compute profit or capital tax.",
        "Rate applied to the profit before tax (taxes are a deductible expense).",
    ]
    return ClosingResult(
        operation=p.operation, amount=value,
        entry=Entry(debit="8900 Direct taxes", credit="Short-term provisions (group 230)", amount=value),
        result=value, display=f"Tax provision {display(value)}", assumptions=notes, sources=[],
    )  # fmt: skip


class ClosingVerifyInput(BaseModel):
    request: ClosingRequest
    computed: ClosingResult


def verify_closing_entry(params: ClosingVerifyInput) -> Verification:
    """Accruals counted again in calendar months when the dates fall on month boundaries,
    otherwise by the day count; delcredere and tax by fractions."""
    p, c = params.request, params.computed
    if p.operation in ACCRUALS:
        assert p.period_start and p.period_end and p.closing_date
        total = days_months(p.period_start, p.period_end)
        after = days_months(p.closing_date + dt.timedelta(days=1), p.period_end)
        part = Fraction(after, total)
        if ACCRUALS[p.operation][0] == "before":
            part = 1 - part
        expected = _given(p.amount) * part
    elif p.operation == "delcredere":
        expected = (
            _given(p.receivables_domestic) * exact(p.rate_domestic or 0)
            + exact(p.receivables_foreign) * exact(p.rate_foreign or 0)
            - exact(p.current_allowance)
        )
    else:
        expected = max(Fraction(0), _given(p.profit_before_tax) * exact(p.tax_rate or 0))
    return verification(
        [check("amount", expected, c.amount, HALF_CENTIME)],
        "recomputed with fractions; accruals from the days after the closing date",
    )


# --------------------------------------------------------------------------- profit allocation


class AllocationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profit: Annotated[float, Field(ge=-1e12, le=1e12)] | None = Field(
        default=None, description="The year's profit (a loss is negative)."
    )
    carried_forward: Amount = Field(default=0, description="Profit carried forward.")
    loss_carried_forward: Amount = Field(default=0, description="Loss carried forward.")
    share_capital: Annotated[float, Field(gt=0, le=1e12)] | None = None
    statutory_capital_reserve: Amount = 0
    statutory_retained_earnings: Amount = 0
    voluntary_reserves: Amount = Field(
        default=0, description="Voluntary retained earnings free for dividends."
    )
    holding: bool = Field(
        default=False, description="Main purpose is holding participations (20 % cap)."
    )
    dividend: Amount | None = Field(
        default=None, description="Gross dividend (before withholding tax)."
    )
    net_dividend: Amount | None = Field(
        default=None,
        description="Dividend the shareholders receive in full, the company bearing the withholding tax.",
    )

    @model_validator(mode="after")
    def _needed(self) -> AllocationRequest:
        if self.profit is None and self.dividend is None and self.net_dividend is None:
            raise ValueError("give the profit, or a dividend for the withholding tax")
        if self.profit is not None and self.share_capital is None:
            raise ValueError("the allocation needs the share capital")
        if self.carried_forward and self.loss_carried_forward:
            raise ValueError("give a profit or a loss carried forward, not both")
        if self.dividend is not None and self.net_dividend is not None:
            raise ValueError("give the gross dividend or the net dividend, not both")
        return self


def _carried(p: AllocationRequest) -> Fraction:
    return exact(p.carried_forward) - exact(p.loss_carried_forward)


class AllocationResult(BaseModel):
    legal_reserve: float | None = Field(
        default=None, description="Allocation to the statutory retained earnings."
    )
    reserve_cap: float | None = Field(
        default=None,
        description="Statutory reserves needed in total (50 % or 20 % of the share capital).",
    )
    distributable: float | None = Field(
        default=None, description="Most that may be paid as dividends."
    )
    dividend_gross: float | None = None
    withholding_tax: float | None = None
    dividend_paid: float | None = Field(default=None, description="Paid to the shareholders.")
    dividend_within_limit: bool | None = None
    carried_forward_after: float | None = None
    entries: list[Entry]
    result: float = Field(
        description="Legal reserve allocation, or the withholding tax when only a dividend is given."
    )
    display: str
    assumptions: list[str]
    sources: list[Source]


def profit_allocation(params: AllocationRequest) -> AllocationResult:
    p, notes, entries = params, [], []
    reserve = cap = distributable = None
    if p.profit is not None:
        capital = _given(p.share_capital)
        cap = capital * (Fraction(20, 100) if p.holding else Fraction(1, 2))
        held = exact(p.statutory_capital_reserve) + exact(p.statutory_retained_earnings)
        base = _given(p.profit) + min(_carried(p), Fraction(0))
        reserve = min(max(base, Fraction(0)) * Fraction(5, 100), max(cap - held, Fraction(0)))
        distributable = max(
            _given(p.profit) + _carried(p) - reserve + exact(p.voluntary_reserves),
            Fraction(0),
        )
        notes += [
            "5 % of the profit, after offsetting a loss carried forward, until the statutory "
            "reserves reach the cap (CO 672).",
            "Statutory reserves above the cap may also be distributed (CO 671 al. 2): not counted.",
        ]
        if reserve:
            entries.append(Entry(debit="2979 Profit of the year", credit="2950 Statutory retained earnings", amount=_money(reserve)))  # fmt: skip
    gross = None
    tax = None
    paid = None
    if p.dividend is not None:
        gross = exact(p.dividend)
        tax = gross * WITHHOLDING
        paid = gross - tax
    elif p.net_dividend is not None:
        paid = exact(p.net_dividend)
        gross = paid / (1 - WITHHOLDING)
        tax = gross - paid
        notes.append(
            "The company bears the withholding tax: the amount paid is net, grossed up at 35/65."
        )
    if gross is not None and tax is not None and paid is not None:
        notes.append("Withholding tax 35 % of the gross dividend, due 30 days after the general meeting's decision (LIA art. 16).")  # fmt: skip
        notes.append(
            "Dividends from capital contribution reserves may be exempt: not taken into account."
        )
        entries.append(Entry(debit="2970 Profit carried forward", credit="Dividends payable (group 220)", amount=_money(gross)))  # fmt: skip
        entries.append(Entry(debit="Dividends payable (group 220)", credit="2206 Withholding tax payable", amount=_money(tax)))  # fmt: skip
    within = None if gross is None or distributable is None else gross <= distributable
    after = None
    if p.profit is not None and reserve is not None:
        after = _given(p.profit) + _carried(p) - reserve - (gross or 0)
    if reserve is not None:
        result = _money(reserve)
        shown = f"Legal reserve {display(result)}; distributable {display(_money(distributable or Fraction(0)))}"
        if tax is not None:
            shown += f"; withholding tax {display(_money(tax))}"
    else:
        result = _money(tax or Fraction(0))
        shown = f"Withholding tax {display(result)} on a gross dividend of {display(_money(gross or Fraction(0)))}"
    if within is False:
        notes.append("The dividend exceeds what may be distributed.")
    return AllocationResult(
        legal_reserve=_money(reserve) if reserve is not None else None,
        reserve_cap=_money(cap) if cap is not None else None,
        distributable=_money(distributable) if distributable is not None else None,
        dividend_gross=_money(gross) if gross is not None else None,
        withholding_tax=_money(tax) if tax is not None else None,
        dividend_paid=_money(paid) if paid is not None else None,
        dividend_within_limit=within,
        carried_forward_after=_money(after) if after is not None else None,
        entries=entries,
        result=result,
        display=shown,
        assumptions=notes,
        sources=[CO, LIA] if p.profit is not None else [LIA],
    )


class AllocationVerifyInput(BaseModel):
    request: AllocationRequest
    computed: AllocationResult


def verify_profit_allocation(params: AllocationVerifyInput) -> Verification:
    """Reserve as the smaller of 5 % and the room left, computed from the room first; tax
    as 35/100 or 35/65."""
    p, c = params.request, params.computed
    checks = []
    if p.profit is not None and p.share_capital is not None:
        room = (
            _given(p.share_capital) / (5 if p.holding else 2)
            - exact(p.statutory_capital_reserve)
            - exact(p.statutory_retained_earnings)
        )
        loss = exact(p.loss_carried_forward)
        five = (_given(p.profit) - loss) / 20
        expected = Fraction(0) if room <= 0 or five <= 0 else min(room, five)
        checks.append(check("legal_reserve", expected, c.legal_reserve or 0, HALF_CENTIME))
    if p.dividend is not None:
        checks.append(
            check(
                "withholding_tax", exact(p.dividend) * 7 / 20, c.withholding_tax or 0, HALF_CENTIME
            )
        )
    if p.net_dividend is not None:
        checks.append(
            check(
                "withholding_tax",
                exact(p.net_dividend) * 35 / 65,
                c.withholding_tax or 0,
                HALF_CENTIME,
            )
        )
    return verification(checks, "recomputed with fractions from the room left under the cap")


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "closing.entry",
        description="Closing entry: accrual or deferral, delcredere or tax provision.",
    )(closing_entry)
    registry.tool(
        "closing.verify_entry", description="Recompute a closing entry.", kind=ValueKind.VALIDATED
    )(verify_closing_entry)
    registry.tool(
        "closing.allocation",
        description="Profit allocation (CO 672, 675) and withholding tax on dividends (LIA).",
    )(profit_allocation)
    registry.tool(
        "closing.verify_allocation",
        description="Recompute a profit allocation.",
        kind=ValueKind.VALIDATED,
    )(verify_profit_allocation)
