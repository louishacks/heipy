"""VAT return (effective method) and the yearly VAT reconciliation of a Swiss company.

- The return follows the ESTV form numbering (form 0535, edition 2024, checked on
  2026-12-08): turnover 200, deductions 220 to 280 (total 289), taxable turnover 299 (200
  minus 289), tax at the normal, reduced and accommodation rates (303, 313, 343), tax on
  acquisitions (383), total tax 399, input tax 400 and 405, later relief 410, corrections
  415, reductions 420, total input tax 479 (400 + 405 + 410 - 415 - 420), amount payable
  500 or credit 510. The rates come from the pinned table of `tools/vat.py` (LTVA art. 25);
  a period that straddles a rate change is refused.
- The reconciliation compares the books with the returns of the year: turnover, output
  tax, input tax. Errors found when the annual accounts are drawn up are corrected at the
  latest in the return of the period in which the 180th day after the end of the financial
  year falls (LTVA art. 72 al. 1, checked on Fedlex 2026-12-08).
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from heipy.errors import ToolError
from heipy.result import Source, ValueKind
from heipy.rules import OFFICIAL_TEXT, LenientDate, fedlex
from heipy.tools.money import cents, display
from heipy.tools.registry import ToolRegistry
from heipy.tools.vat import RATES
from heipy.verify import HALF_CENTIME, Tolerance, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 8)
FORM = Source(
    url="https://www.estv2.admin.ch/mwst/formulare/mwst-form-0535-04-2024-fr.pdf",
    institution="Swiss Federal Tax Administration (ESTV/AFC)",
    dataset_id="Form 0535",
    title="Décompte TVA, méthode effective: chiffres 200 à 510 (formulaire 0535, édition 2024)",
    retrieved_at=dt.datetime.combine(CHECKED_ON, dt.time(), tzinfo=dt.UTC),
    units="CHF",
    licence=OFFICIAL_TEXT,
)
LTVA = fedlex("2009/615", "SR 641.20", "Loi sur la TVA (LTVA), art. 25, 72", CHECKED_ON)
Amount = Annotated[float, Field(ge=0, le=1e12)]
# Days after the end of the financial year (LTVA art. 72 al. 1).
CORRECTION_DAYS = 180


def _money(x: Fraction) -> float:
    return float(cents(Decimal(x.numerator) / Decimal(x.denominator))) if x else 0.0


# --------------------------------------------------------------------------- return


class VatReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period_start: LenientDate = Field(description="First day of the return period.")
    period_end: LenientDate = Field(description="Last day of the return period.")
    amounts_include_vat: bool = Field(
        default=False, description="The turnover amounts include the VAT."
    )
    turnover: Amount = Field(description="Figure 200: total consideration (worldwide).")
    exempt: Amount = Field(default=0, description="Figure 220: exempt supplies (exports...).")
    abroad: Amount = Field(default=0, description="Figure 221: supplies abroad.")
    notification: Amount = Field(
        default=0, description="Figure 225: transfers under the notification procedure."
    )
    excluded: Amount = Field(
        default=0, description="Figure 230: supplies excluded from the tax, not opted."
    )
    reductions: Amount = Field(default=0, description="Figure 235: discounts, rebates, losses.")
    other_deductions: Amount = Field(default=0, description="Figure 280: other deductions.")
    normal: Amount = Field(default=0, description="Taxable turnover at the normal rate.")
    reduced: Amount = Field(default=0, description="Taxable turnover at the reduced rate.")
    accommodation: Amount = Field(
        default=0, description="Taxable turnover at the accommodation rate."
    )
    acquisitions: Amount = Field(
        default=0, description="Figure 383: services from abroad, taxed at the normal rate."
    )
    input_materials: Amount = Field(
        default=0,
        description="Figure 400: input tax (impôt préalable, Vorsteuer, imposta precedente) on "
        "materials and services; a single input tax amount goes here.",
    )
    input_investments: Amount = Field(
        default=0, description="Figure 405: input tax on investments and other costs."
    )
    relief: Amount = Field(default=0, description="Figure 410: later input tax relief.")
    input_corrections: Amount = Field(
        default=0, description="Figure 415: corrections for mixed use and own use."
    )
    input_reductions: Amount = Field(
        default=0, description="Figure 420: reductions for subsidies and similar."
    )
    rest_at: Literal["normal", "reduced", "accommodation"] | None = Field(
        default=None,
        description='Rate of the taxable turnover not split by rate ("the rest at the normal '
        'rate"): Python puts figure 299 minus the amounts given at the other rates there. '
        "Leave that rate's amount empty.",
    )

    @model_validator(mode="after")
    def _period(self) -> VatReturnRequest:
        if self.period_end < self.period_start:
            raise ValueError("the period ends before it starts")
        if self.rest_at is not None:
            deductions = sum(
                (exact(x) for x in (self.exempt, self.abroad, self.notification, self.excluded,
                                    self.reductions, self.other_deductions)),
                Fraction(0),
            )  # fmt: skip
            others = sum(
                (exact(getattr(self, r)) for r in ("normal", "reduced", "accommodation")
                 if r != self.rest_at),
                Fraction(0),
            )  # fmt: skip
            rest = exact(self.turnover) - deductions - others
            if rest < 0:
                raise ValueError("the amounts at the other rates exceed the taxable turnover")
            setattr(self, self.rest_at, float(rest))
            self.rest_at = None
        return self


class Line(BaseModel):
    figure: str
    base: float | None = None
    amount: float


class VatReturnResult(BaseModel):
    deductions: float = Field(description="Figure 289: total deductions.")
    taxable: float = Field(description="Figure 299: taxable turnover.")
    split_difference: float = Field(
        description="Taxable turnover minus the turnover split by rate (should be 0)."
    )
    tax_due: float = Field(description="Figure 399: total tax.")
    input_tax: float = Field(description="Figure 479: total input tax.")
    payable: float = Field(description="Figure 500: amount payable.")
    credit: float = Field(description="Figure 510: credit of the taxable person.")
    lines: list[Line]
    due_date: dt.date = Field(description="Payment due 60 days after the period (LTVA art. 86).")
    result: float = Field(description="Amount payable, negative for a credit.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _rates(p: VatReturnRequest) -> tuple[Fraction, Fraction, Fraction]:
    first, last = RATES.at(p.period_start).value, RATES.at(p.period_end).value
    if first != last:
        raise ToolError("The period straddles a VAT rate change: file one return for each rate")
    if p.accommodation and first.accommodation_until and p.period_end > first.accommodation_until:
        raise ToolError(f"No accommodation rate is known after {first.accommodation_until}")
    return exact(first.normal), exact(first.reduced), exact(first.accommodation)


def _tax(base: Fraction, rate: Fraction, gross: bool) -> Fraction:
    return base * rate / (1 + rate) if gross else base * rate


def vat_return(params: VatReturnRequest) -> VatReturnResult:
    p = params
    normal, reduced, accommodation = _rates(p)
    deductions = sum(
        (exact(x) for x in (p.exempt, p.abroad, p.notification, p.excluded, p.reductions,
                            p.other_deductions)),
        Fraction(0),
    )  # fmt: skip
    taxable = exact(p.turnover) - deductions
    if taxable < 0:
        raise ToolError("The deductions (figure 289) exceed the turnover (figure 200)")
    split = exact(p.normal) + exact(p.reduced) + exact(p.accommodation)
    if taxable > 0 and split == 0:
        raise ToolError("Give the taxable turnover by rate (normal, reduced, accommodation)")
    gross = p.amounts_include_vat
    taxes = {
        "303": _money(_tax(exact(p.normal), normal, gross)),
        "313": _money(_tax(exact(p.reduced), reduced, gross)),
        "343": _money(_tax(exact(p.accommodation), accommodation, gross)),
        "383": _money(exact(p.acquisitions) * normal),
    }
    bases = {"303": p.normal, "313": p.reduced, "343": p.accommodation, "383": p.acquisitions}
    tax_due = sum((exact(v) for v in taxes.values()), Fraction(0))
    input_tax = (
        exact(p.input_materials) + exact(p.input_investments) + exact(p.relief)
        - exact(p.input_corrections) - exact(p.input_reductions)
    )  # fmt: skip
    net = tax_due - input_tax
    payable, credit = _money(max(net, Fraction(0))), _money(max(-net, Fraction(0)))
    # Every figure of the form that is filled in, not only the totals.
    deduction_figures = {
        "220": p.exempt,
        "221": p.abroad,
        "225": p.notification,
        "230": p.excluded,
        "235": p.reductions,
        "280": p.other_deductions,
    }
    input_figures = {"400": p.input_materials, "405": p.input_investments, "410": p.relief,
                     "415": p.input_corrections, "420": p.input_reductions}  # fmt: skip
    lines = [
        Line(figure="200", amount=p.turnover),
        *(Line(figure=f, amount=a) for f, a in deduction_figures.items() if a),
        Line(figure="289", amount=_money(deductions)),
        Line(figure="299", amount=_money(taxable)),
        *(Line(figure=f, base=bases[f], amount=taxes[f]) for f in taxes if bases[f]),
        Line(figure="399", amount=_money(tax_due)),
        *(Line(figure=f, amount=a) for f, a in input_figures.items() if a),
        Line(figure="479", amount=_money(input_tax)),
        Line(figure="500" if net >= 0 else "510", amount=payable if net >= 0 else credit),
    ]
    notes = [
        f"Rates {float(normal) * 100:g} %, {float(reduced) * 100:g} % and "
        f"{float(accommodation) * 100:g} % for the period {p.period_start} to {p.period_end}.",
        "Turnover amounts include the VAT: the tax is the VAT part of each amount."
        if gross
        else "Turnover amounts without VAT: the tax is the rate times each amount.",
    ]
    difference = _money(taxable - split)
    if difference:
        notes.append(
            "The taxable turnover (figure 299) differs from the turnover split by rate: "
            "check the deductions and the split."
        )
    if p.acquisitions:
        notes.append("Acquisitions taxed at the normal rate.")
    shown = (
        f"Amount payable {display(payable)} (figure 500)"
        if net >= 0
        else f"Credit {display(credit)} (figure 510)"
    )
    return VatReturnResult(
        deductions=_money(deductions),
        taxable=_money(taxable),
        split_difference=difference,
        tax_due=_money(tax_due),
        input_tax=_money(input_tax),
        payable=payable,
        credit=credit,
        lines=lines,
        due_date=p.period_end + dt.timedelta(days=60),
        result=payable if net >= 0 else -credit,
        display=shown,
        assumptions=notes,
        sources=[FORM, LTVA],
    )


class VatReturnVerifyInput(BaseModel):
    request: VatReturnRequest
    computed: VatReturnResult


def verify_vat_return(params: VatReturnVerifyInput) -> Verification:
    """The balance recomputed in one sum: each tax as a fraction of its amount, the input
    tax subtracted, rounding to the centime only at the end (each figure rounded at most a
    half centime: five figures, so 2.5 centimes of tolerance)."""
    p, c = params.request, params.computed
    rate = RATES.at(p.period_start).value

    def factor(r: Fraction) -> Fraction:
        return r / (1 + r) if p.amounts_include_vat else r

    balance = (
        exact(p.normal) * factor(exact(rate.normal))
        + exact(p.reduced) * factor(exact(rate.reduced))
        + exact(p.accommodation) * factor(exact(rate.accommodation))
        + exact(p.acquisitions) * exact(rate.normal)
        - exact(p.input_materials) - exact(p.input_investments) - exact(p.relief)
        + exact(p.input_corrections) + exact(p.input_reductions)
    )  # fmt: skip
    taxable = exact(p.turnover) - sum(
        (exact(x) for x in (p.exempt, p.abroad, p.notification, p.excluded, p.reductions,
                            p.other_deductions)),
        Fraction(0),
    )  # fmt: skip
    return verification(
        [
            check("result", balance, c.result, Tolerance(absolute=0.025)),
            check("taxable", taxable, c.taxable, HALF_CENTIME),
        ],
        "recomputed as one sum with fractions, rounded once",
    )


# --------------------------------------------------------------------------- reconciliation


class ReconciliationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year_end: LenientDate = Field(description="Last day of the financial year.")
    booked_turnover: Amount | None = Field(
        default=None, description="Turnover in the books (revenue accounts, without VAT)."
    )
    declared_turnover: list[Amount] = Field(
        default_factory=list, max_length=12, description="Figure 200 of each return of the year."
    )
    booked_output_tax: Amount | None = Field(
        default=None, description="VAT owed booked in the year (account 2200)."
    )
    declared_tax: list[Amount] = Field(
        default_factory=list, max_length=12, description="Figure 399 of each return."
    )
    booked_input_tax: Amount | None = Field(
        default=None, description="Input tax booked in the year (accounts 1170, 1171)."
    )
    declared_input_tax: list[Amount] = Field(
        default_factory=list, max_length=12, description="Figure 479 of each return."
    )
    tolerance: Amount = Field(default=0, description="Differences up to this are accepted.")

    @model_validator(mode="after")
    def _pairs(self) -> ReconciliationRequest:
        pairs = [
            (self.booked_turnover, self.declared_turnover),
            (self.booked_output_tax, self.declared_tax),
            (self.booked_input_tax, self.declared_input_tax),
        ]
        if not any(b is not None and d for b, d in pairs):
            raise ValueError("give a booked amount and the declared amounts to compare")
        return self


class Comparison(BaseModel):
    item: str
    booked: float
    declared: float
    difference: float = Field(description="Booked minus declared.")
    matches: bool


class ReconciliationResult(BaseModel):
    comparisons: list[Comparison]
    differences: int
    correction_deadline: dt.date = Field(
        description="180th day after the year end: the correction goes in that period's return."
    )
    result: float = Field(description="Largest difference in absolute value.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def vat_reconciliation(params: ReconciliationRequest) -> ReconciliationResult:
    p = params
    items = [
        ("turnover", p.booked_turnover, p.declared_turnover),
        ("output tax", p.booked_output_tax, p.declared_tax),
        ("input tax", p.booked_input_tax, p.declared_input_tax),
    ]
    rows = []
    for item, booked, declared in items:
        if booked is None or not declared:
            continue
        total = sum((exact(x) for x in declared), Fraction(0))
        diff = exact(booked) - total
        rows.append(
            Comparison(
                item=item,
                booked=booked,
                declared=_money(total),
                difference=_money(diff),
                matches=abs(diff) <= exact(p.tolerance),
            )  # fmt: skip
        )
    deadline = p.year_end + dt.timedelta(days=CORRECTION_DAYS)
    bad = [r for r in rows if not r.matches]
    largest = max((abs(r.difference) for r in rows), default=0.0)
    notes = [
        "A difference is not always an error: exempt or excluded turnover, other income, "
        "own use or a period booked late can explain it.",
        f"Errors found are corrected at the latest in the return of the period that holds "
        f"{deadline} (180 days after the year end, LTVA art. 72), with form 550.",
    ]
    shown = (
        f"{len(bad)} difference(s), largest {display(largest)}"
        if bad
        else "The books match the returns"
    )
    return ReconciliationResult(
        comparisons=rows,
        differences=len(bad),
        correction_deadline=deadline,
        result=largest,
        display=shown,
        assumptions=notes,
        sources=[LTVA],
    )


class ReconciliationVerifyInput(BaseModel):
    request: ReconciliationRequest
    computed: ReconciliationResult


def verify_vat_reconciliation(params: ReconciliationVerifyInput) -> Verification:
    """Each difference recomputed as booked minus the sum of the declared amounts."""
    p, c = params.request, params.computed
    declared = {
        "turnover": (p.booked_turnover, p.declared_turnover),
        "output tax": (p.booked_output_tax, p.declared_tax),
        "input tax": (p.booked_input_tax, p.declared_input_tax),
    }
    checks = []
    for row in c.comparisons:
        booked, amounts = declared[row.item]
        expected = exact(booked or 0) - sum(exact(a) for a in amounts)
        checks.append(check(row.item, expected, row.difference, HALF_CENTIME))
    return verification(checks, "differences recomputed from the declared amounts")


def register(registry: ToolRegistry) -> None:
    registry.tool("vatreturn.compute", description="VAT return, effective method (ESTV figures).")(
        vat_return
    )
    registry.tool(
        "vatreturn.verify", description="Recompute a VAT return.", kind=ValueKind.VALIDATED
    )(verify_vat_return)
    registry.tool(
        "vatreturn.reconcile", description="Reconcile the books with the VAT returns of the year."
    )(vat_reconciliation)
    registry.tool(
        "vatreturn.verify_reconcile",
        description="Recompute a VAT reconciliation.",
        kind=ValueKind.VALIDATED,
    )(verify_vat_reconciliation)
