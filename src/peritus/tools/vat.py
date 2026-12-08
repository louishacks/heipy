"""Swiss VAT (MWST/TVA): rates by date, net/gross conversion, VAT due under the effective
method and the net tax rate method (TDFN/Saldosteuersatz), and the registration threshold.

The rules are a pinned table copied from the official texts (LTVA SR 641.20 and the ESTV
ordinance on net tax rates SR 641.202.62), each with its source and the date it was
checked. `vat.rules` returns the rules in force on a date (labelled `retrieved`);
`vat.calculate` computes with exact decimals; `vat.verify` recomputes the headline value
with fractions, independently.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from peritus.errors import ToolError
from peritus.result import Source, ValueKind
from peritus.rules import OFFICIAL_TEXT, LenientDate, Period, RuleTable, fedlex
from peritus.tools.money import cents, dec, display, money, percent
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO
from peritus.verify import HALF_CENTIME, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 7)

LTVA = fedlex(
    "2009/615",
    "SR 641.20",
    "Loi sur la TVA (LTVA), art. 10 (registration), 25 (rates), 37 (net tax rates)",
    CHECKED_ON,
).model_copy(update={"units": "decimal rates, CHF"})
TDFN_ORDINANCE = Source(
    url="https://www.fedlex.admin.ch/eli/cc/2024/500/fr",
    institution="Swiss Federal Tax Administration (ESTV/AFC), published on Fedlex",
    dataset_id="SR 641.202.62",
    title="Ordonnance de l'AFC du 5 septembre 2024 sur la valeur des taux de la dette fiscale "
    "nette par branche et activité (in force since 2025-01-01)",
    retrieved_at=LTVA.retrieved_at,
    units="decimal rates",
    licence=OFFICIAL_TEXT,
)

Category = Literal["normal", "reduced", "accommodation"]


class _Rates(BaseModel):
    normal: Decimal
    reduced: Decimal
    accommodation: Decimal
    accommodation_until: dt.date | None = None  # art. 25 al. 4: special rate is temporary


# Art. 25 LTVA: rates 2018-2023, and since 2024 (raised to finance AHV 21).
RATES = RuleTable(
    "Swiss VAT rates",
    checked_on=CHECKED_ON,
    periods=[
        Period(
            dt.date(2018, 1, 1),
            dt.date(2023, 12, 31),
            _Rates(
                normal=Decimal("0.077"), reduced=Decimal("0.025"), accommodation=Decimal("0.037")
            ),
            sources=[LTVA],
        ),
        Period(
            dt.date(2024, 1, 1),
            None,
            _Rates(
                normal=Decimal("0.081"),
                reduced=Decimal("0.026"),
                accommodation=Decimal("0.038"),
                accommodation_until=dt.date(2027, 12, 31),
            ),
            sources=[LTVA],
        ),
    ],
)
# SR 641.202.62, annex: the ten net tax rates in force since 2025-01-01.
NET_TAX_RATES = RuleTable(
    "Swiss VAT net tax rates",
    checked_on=CHECKED_ON,
    periods=[
        Period(
            dt.date(2025, 1, 1),
            None,
            tuple(
                Decimal(r)
                for r in (
                    "0.001",
                    "0.006",
                    "0.013",
                    "0.021",
                    "0.030",
                    "0.037",
                    "0.045",
                    "0.053",
                    "0.062",
                    "0.068",
                )
            ),
            sources=[TDFN_ORDINANCE],
        )
    ],
)
# Art. 37 al. 1 LTVA, amounts in force since 2024-01-01.
NET_TAX_MAX_TURNOVER = Decimal("5024000")
NET_TAX_MAX_TAX = Decimal("108000")
# Art. 10 al. 2 let. a and c LTVA.
REGISTRATION_THRESHOLD = Decimal("100000")
NONPROFIT_THRESHOLD = Decimal("250000")

Amount = Annotated[float, Field(ge=0, le=1e12)]


# --------------------------------------------------------------------------- rules


class RulesInput(BaseModel):
    """Takes the whole skill input; only `date` matters."""

    model_config = ConfigDict(extra="ignore")
    date: LenientDate | None = None


class VatRules(BaseModel):
    date: dt.date
    normal_rate: float = Field(json_schema_extra=RATIO)
    reduced_rate: float = Field(json_schema_extra=RATIO)
    accommodation_rate: float | None = Field(json_schema_extra=RATIO)
    net_tax_rates: list[float] = Field(
        description="Allowed net tax rates; empty before 2025.", json_schema_extra=RATIO
    )
    net_tax_max_turnover: float
    net_tax_max_tax: float
    registration_threshold: float
    nonprofit_threshold: float
    checked_on: dt.date
    notes: list[str]
    sources: list[Source]


def rules(params: RulesInput) -> VatRules:
    day = params.date or dt.date.today()
    rule = RATES.at(day)
    rates = rule.value
    notes = list(rule.notes)
    accommodation: Decimal | None = rates.accommodation
    if rates.accommodation_until and day > rates.accommodation_until:
        accommodation = None
        notes.append(
            f"The special accommodation rate is limited to {rates.accommodation_until} "
            "(art. 25 al. 4 LTVA); no rate is known after that date."
        )
    if day >= dt.date(2026, 11, 29):
        notes.append(
            "The rise of the standard rate to 8.5 % for the 13th AHV pension was rejected in "
            "the vote of 2026-11-29."
        )
    sources = list(rule.sources)
    tdfn: tuple[Decimal, ...] = ()
    if day >= NET_TAX_RATES.first_day:
        net = NET_TAX_RATES.at(day)
        tdfn = net.value
        sources += net.sources
    return VatRules(
        date=day,
        normal_rate=float(rates.normal),
        reduced_rate=float(rates.reduced),
        accommodation_rate=float(accommodation) if accommodation is not None else None,
        net_tax_rates=[float(r) for r in tdfn],
        net_tax_max_turnover=float(NET_TAX_MAX_TURNOVER),
        net_tax_max_tax=float(NET_TAX_MAX_TAX),
        registration_threshold=float(REGISTRATION_THRESHOLD),
        nonprofit_threshold=float(NONPROFIT_THRESHOLD),
        checked_on=CHECKED_ON,
        notes=notes,
        sources=sources,
    )


# --------------------------------------------------------------------------- requests


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: LenientDate | None = Field(
        default=None,
        description="Date of the supply or end of the period (a year alone means its "
        "31 December); default: today.",
    )


class AddVatInput(_Input):
    operation: Literal["add_vat"]
    amount: Amount = Field(description="Amount excluding VAT.")
    category: Category = "normal"


class ExtractVatInput(_Input):
    operation: Literal["extract_vat"]
    amount: Amount = Field(description="Amount including VAT.")
    category: Category = "normal"


class Sale(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Amount
    category: Category = "normal"
    includes_vat: bool = True


class EffectiveMethodInput(_Input):
    operation: Literal["effective_method"]
    sales: Annotated[list[Sale], Field(min_length=1, max_length=1000)]
    input_tax: Amount = Field(default=0.0, description="Deductible input VAT of the period.")


class NetTaxRateInput(_Input):
    operation: Literal["net_tax_rate_method"]
    turnover_incl_vat: Amount = Field(description="Taxable turnover of the period, VAT included.")
    net_tax_rate: Annotated[float, Field(gt=0, lt=0.2, json_schema_extra=RATIO)] = Field(
        description="Net tax rate approved by the ESTV, as a decimal (0.062 = 6.2 %)."
    )


class CompareMethodsInput(_Input):
    operation: Literal["compare_methods"]
    turnover_incl_vat: Amount
    category: Category = "normal"
    input_tax: Amount = 0.0
    net_tax_rate: Annotated[float, Field(gt=0, lt=0.2, json_schema_extra=RATIO)]


class RegistrationInput(_Input):
    operation: Literal["registration_check"]
    annual_turnover: Amount = Field(description="Worldwide turnover from taxable supplies.")
    nonprofit: bool = Field(
        default=False,
        description="Volunteer-run non-profit sports or cultural association, or public-"
        "interest organisation (threshold CHF 250,000).",
    )


VatRequest = Annotated[
    AddVatInput
    | ExtractVatInput
    | EffectiveMethodInput
    | NetTaxRateInput
    | CompareMethodsInput
    | RegistrationInput,
    Field(discriminator="operation"),
]


class CalculateRequest(RootModel[VatRequest]):
    """One Swiss VAT calculation, selected by `operation`."""


class CalculateInput(BaseModel):
    request: VatRequest
    rules: VatRules


class VatResult(BaseModel):
    operation: str
    result: float = Field(description="The headline value (see `headline`).")
    headline: str
    unit: str
    display: str
    date: dt.date
    rates_used: dict[str, float] = Field(json_schema_extra=RATIO)
    details: dict[str, float | bool | str | None]
    formula: str
    assumptions: list[str]


# --------------------------------------------------------------------------- calculations


def _rate(rules_: VatRules, category: str) -> Decimal:
    value = getattr(rules_, f"{category}_rate")
    if value is None:
        raise ToolError(f"No {category} VAT rate is known for {rules_.date}.")
    return dec(value)


def _net_tax_rate(rules_: VatRules, value: float) -> Decimal:
    if not rules_.net_tax_rates:
        raise ToolError(
            f"Net tax rates are pinned only from {NET_TAX_RATES.first_day} (SR 641.202.62); "
            f"none for {rules_.date}."
        )
    rate = dec(value)
    allowed = [dec(r) for r in rules_.net_tax_rates]
    if rate not in allowed:
        listed = ", ".join(percent(r) for r in allowed)
        raise ToolError(f"{percent(rate)} is not an official net tax rate ({listed}).")
    return rate


def _common(rules_: VatRules) -> list[str]:
    return [*rules_.notes, "Amounts are rounded to the centime at the end, half up."]


def _chf(amount: float) -> str:
    """Whole francs with Swiss thousands separators: 5'024'000."""
    return f"{amount:,.0f}".replace(",", "'")


def _vat_in_gross(gross: Decimal, rate: Decimal) -> Decimal:
    return gross * rate / (1 + rate)


def calculate(params: CalculateInput) -> VatResult:
    req, r = params.request, params.rules
    common = _common(r)

    if isinstance(req, AddVatInput):
        rate = _rate(r, req.category)
        net = dec(req.amount)
        vat = net * rate
        return VatResult(
            operation=req.operation,
            result=money(net + vat),
            headline="amount including VAT",
            unit="CHF",
            display=display(cents(net + vat)),
            date=r.date,
            rates_used={req.category: float(rate)},
            details={"net": money(net), "vat": money(vat), "gross": money(net + vat)},
            formula="VAT = net x rate; gross = net + VAT",
            assumptions=[f"{req.category} rate {percent(rate)} on {r.date}.", *common],
        )

    if isinstance(req, ExtractVatInput):
        rate = _rate(r, req.category)
        gross = dec(req.amount)
        vat = _vat_in_gross(gross, rate)
        return VatResult(
            operation=req.operation,
            result=money(vat),
            headline="VAT contained in the amount",
            unit="CHF",
            display=display(cents(vat)),
            date=r.date,
            rates_used={req.category: float(rate)},
            details={"gross": money(gross), "vat": money(vat), "net": money(gross - vat)},
            formula="VAT = gross x rate / (1 + rate); net = gross - VAT",
            assumptions=[f"{req.category} rate {percent(rate)} on {r.date}.", *common],
        )

    if isinstance(req, EffectiveMethodInput):
        used: dict[str, float] = {}
        output_tax = Decimal(0)
        by_category: dict[str, Decimal] = {}
        for sale in req.sales:
            rate = _rate(r, sale.category)
            used[sale.category] = float(rate)
            amount = dec(sale.amount)
            tax = _vat_in_gross(amount, rate) if sale.includes_vat else amount * rate
            output_tax += tax
            by_category[sale.category] = by_category.get(sale.category, Decimal(0)) + tax
        due = output_tax - dec(req.input_tax)
        details: dict[str, float | bool | str | None] = {
            "output_tax": money(output_tax),
            "input_tax": money(dec(req.input_tax)),
            "vat_due": money(due),
            "refund": due < 0,
        }
        details |= {f"output_tax_{c}": money(t) for c, t in by_category.items()}
        return VatResult(
            operation=req.operation,
            result=money(due),
            headline="VAT due (negative: refund)",
            unit="CHF",
            display=display(cents(due)),
            date=r.date,
            rates_used=used,
            details=details,
            formula="VAT due = sum of output tax per sale - deductible input tax",
            assumptions=[
                "Effective method (art. 36 LTVA). The input tax is taken as given: its "
                "deductibility is not checked.",
                *common,
            ],
        )

    if isinstance(req, NetTaxRateInput):
        rate = _net_tax_rate(r, req.net_tax_rate)
        turnover = dec(req.turnover_incl_vat)
        due = turnover * rate
        return VatResult(
            operation=req.operation,
            result=money(due),
            headline="VAT due",
            unit="CHF",
            display=display(cents(due)),
            date=r.date,
            rates_used={"net_tax_rate": float(rate)},
            details={
                "turnover_incl_vat": money(turnover),
                "vat_due": money(due),
                "within_turnover_limit": turnover <= dec(r.net_tax_max_turnover),
                "within_tax_limit": due <= dec(r.net_tax_max_tax),
            },
            formula="VAT due = taxable turnover including VAT x net tax rate",
            assumptions=[
                f"Net tax rate method (art. 37 LTVA) at {percent(rate)}; input tax is not "
                "deducted, the rate already accounts for it.",
                f"The limits (turnover CHF {_chf(r.net_tax_max_turnover)}, tax CHF "
                f"{_chf(r.net_tax_max_tax)}) apply to a full year; the check uses the "
                "amounts as given.",
                *common,
            ],
        )

    if isinstance(req, CompareMethodsInput):
        rate = _rate(r, req.category)
        tdfn = _net_tax_rate(r, req.net_tax_rate)
        turnover = dec(req.turnover_incl_vat)
        effective = _vat_in_gross(turnover, rate) - dec(req.input_tax)
        net_method = turnover * tdfn
        diff = net_method - effective
        cheaper = "effective" if diff > 0 else "net_tax_rate" if diff < 0 else "equal"
        return VatResult(
            operation=req.operation,
            result=money(diff),
            headline="VAT due with the net tax rate minus VAT due with the effective method",
            unit="CHF",
            display=display(cents(diff)),
            date=r.date,
            rates_used={req.category: float(rate), "net_tax_rate": float(tdfn)},
            details={
                "turnover_incl_vat": money(turnover),
                "effective_vat_due": money(effective),
                "net_tax_rate_vat_due": money(net_method),
                "cheaper_method": cheaper,
            },
            formula="effective = turnover x rate / (1 + rate) - input tax; "
            "net tax rate = turnover x net tax rate",
            assumptions=[
                "Tax due only: the effective method also costs more bookkeeping, and a "
                "switch is bound by minimum periods (art. 37 al. 4 LTVA).",
                *common,
            ],
        )

    assert isinstance(req, RegistrationInput)
    threshold = dec(r.nonprofit_threshold if req.nonprofit else r.registration_threshold)
    liable = dec(req.annual_turnover) >= threshold
    return VatResult(
        operation=req.operation,
        result=1.0 if liable else 0.0,
        headline="1 = must register for VAT, 0 = exempt",
        unit="flag",
        display="must register" if liable else "exempt from registration",
        date=r.date,
        rates_used={},
        details={
            "annual_turnover": money(dec(req.annual_turnover)),
            "threshold": money(threshold),
            "liable": liable,
        },
        formula="liable when worldwide turnover from taxable supplies >= threshold",
        assumptions=[
            "Art. 10 al. 2 LTVA. Excluded supplies (art. 21) do not count; voluntary "
            "registration is possible below the threshold. Special cases (foreign companies, "
            "telecom/electronic services) are not covered.",
            *r.notes,
        ],
    )


# --------------------------------------------------------------------------- verification


class VerifyInput(BaseModel):
    request: VatRequest
    rules: VatRules
    computed: VatResult


_f = exact


def _independent(req: VatRequest, r: VatRules) -> Fraction:
    def rate(c: str) -> Fraction:
        return _f(getattr(r, f"{c}_rate"))

    if isinstance(req, AddVatInput):
        return _f(req.amount) * (1 + rate(req.category))
    if isinstance(req, ExtractVatInput):
        return _f(req.amount) - _f(req.amount) / (1 + rate(req.category))
    if isinstance(req, EffectiveMethodInput):
        total = Fraction(0)
        for s in req.sales:
            x, k = _f(s.amount), rate(s.category)
            total += x - x / (1 + k) if s.includes_vat else x * k
        return total - _f(req.input_tax)
    if isinstance(req, NetTaxRateInput):
        return _f(req.turnover_incl_vat) * _f(req.net_tax_rate)
    if isinstance(req, CompareMethodsInput):
        t = _f(req.turnover_incl_vat)
        effective = t - t / (1 + rate(req.category)) - _f(req.input_tax)
        return t * _f(req.net_tax_rate) - effective
    threshold = r.nonprofit_threshold if req.nonprofit else r.registration_threshold
    return Fraction(1 if _f(req.annual_turnover) >= _f(threshold) else 0)


def verify(params: VerifyInput) -> Verification:
    expected = _independent(params.request, params.rules)
    return verification(
        [check("result", expected, params.computed.result, HALF_CENTIME)],
        "independent recomputation with exact fractions",
        conditions={"same operation": params.computed.operation == params.request.operation},
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "vat.rules",
        description="Swiss VAT rules in force on a date (rates, net tax rates, thresholds) "
        "from a pinned table of the official texts, with sources.",
        kind=ValueKind.RETRIEVED,
    )(rules)
    registry.tool(
        "vat.calculate",
        description="One Swiss VAT calculation (add or extract VAT, VAT due with the effective "
        "or the net tax rate method, comparison, registration check).",
    )(calculate)
    registry.tool(
        "vat.verify",
        description="Recompute a vat.calculate result independently with exact fractions.",
        kind=ValueKind.VALIDATED,
    )(verify)
