"""Swiss rent adjustment from the reference mortgage rate, with a request letter.

The reference rate history is a pinned table of the Federal Office for Housing (BWO/OFL).
`rent.reference_rates` returns the rate the rent is based on and the rate at the date asked
(labelled `retrieved`); `rent.adjust` computes the change the rules allow; `rent.verify`
recomputes it with fractions; `rent.letter` fills a fixed letter template (no model).

Rules (OBLF, SR 221.213.11):
- art. 13 al. 1 let. c: below a 5 % rate, each +0.25 point allows +3 % of the rent; n points
  together allow +3n % (not compounded). A fall must be passed on in proportion: the rent
  that +3n % would have produced is brought back, so -n quarter points give
  1 - 1/(1 + 0.03 n), i.e. 2.91 % for one step and 5.66 % for two (BWO FAQ).
- art. 16: inflation may be passed on up to 40 % of the rise of the CPI.
- General cost increases: optional flat rate per year given by the person (practice and
  case law vary; nothing is assumed).
The partial changes are added, as tenant and landlord rent calculators do. Rates of 5 % and
more (art. 13 al. 1 let. a-b) do not occur since the reference rate exists (2008) and are
refused.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.letters import Letter, Party, amount
from peritus.result import Source, ValueKind
from peritus.rules import LenientDate, Period, RuleTable, fedlex
from peritus.tools.money import cents, dec, display, money
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO
from peritus.verify import HALF_CENTIME, Verification, check, exact, verification

CHECKED_ON = dt.date(2026, 12, 7)
QUARTER = Decimal("0.0025")
STEP = Decimal("0.03")

BWO = Source(
    url="https://www.bwo.admin.ch/fr/evolution-du-taux-de-reference-et-du-taux-dinteret-moyen",
    institution="Federal Office for Housing (BWO/OFL)",
    title="Evolution du taux de référence et du taux d'intérêt moyen (published 2026-12-01)",
    retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
    licence="Official information of the Swiss Confederation",
)
BWO_FAQ = Source(
    url="https://www.bwo.admin.ch/fr/taux-de-reference",
    institution="Federal Office for Housing (BWO/OFL)",
    title="Taux d'intérêt de référence, questions 1-4: +3 % / -2.91 % per 0.25 point, "
    "request in writing, 30 days to answer",
    retrieved_at=dt.datetime(2026, 12, 7, tzinfo=dt.UTC),
    licence="Official information of the Swiss Confederation",
)
OBLF = fedlex(
    "1990/835_835_835",
    "SR 221.213.11",
    "OBLF art. 13 (mortgage rate) and art. 16 (inflation, at most 40 % of the CPI rise)",
    CHECKED_ON,
)
CO = fedlex("27/317_321_377", "SR 220", "CO art. 270a (reduction request)", CHECKED_ON)

# (valid from, rate in %): every change since the reference rate was introduced.
_CHANGES = [
    (dt.date(2008, 9, 10), "3.50"),
    (dt.date(2009, 6, 3), "3.25"),
    (dt.date(2009, 9, 2), "3.00"),
    (dt.date(2010, 12, 2), "2.75"),
    (dt.date(2011, 12, 2), "2.50"),
    (dt.date(2012, 6, 2), "2.25"),
    (dt.date(2013, 9, 3), "2.00"),
    (dt.date(2015, 6, 2), "1.75"),
    (dt.date(2017, 6, 2), "1.50"),
    (dt.date(2020, 3, 3), "1.25"),
    (dt.date(2023, 6, 2), "1.50"),
    (dt.date(2023, 12, 2), "1.75"),
    (dt.date(2025, 3, 4), "1.50"),
    (dt.date(2025, 9, 2), "1.25"),
]
REFERENCE_RATE = RuleTable(
    "Swiss reference mortgage rate",
    checked_on=CHECKED_ON,
    periods=[
        Period(
            start,
            nxt - dt.timedelta(days=1) if nxt else None,
            Decimal(rate) / 100,
            [BWO],
        )
        for (start, rate), nxt in zip(_CHANGES, [d for d, _ in _CHANGES[1:]] + [None], strict=True)
    ],
)

Amount = Annotated[float, Field(gt=0, le=1e7)]
Rate = Annotated[float, Field(ge=0, lt=0.05, json_schema_extra=RATIO)]


class RentRequest(BaseModel):
    """A net rent, what it is based on, and the date of the adjustment."""

    model_config = ConfigDict(extra="forbid")
    net_rent: Amount = Field(description="Current net rent per month, without charges.")
    basis_rate: Rate | None = Field(
        default=None,
        description="Reference rate the rent is based on (stated in the lease or the last "
        "rent change), e.g. 0.0175 for 1.75 %.",
    )
    basis_date: LenientDate | None = Field(
        default=None,
        description="Date the rent was last fixed; gives the basis rate when it is not known.",
    )
    date: LenientDate | None = Field(
        default=None, description="Date of the adjustment; default: today."
    )
    cpi_basis: Annotated[float, Field(gt=0)] | None = Field(
        default=None, description="Consumer price index (points) when the rent was fixed."
    )
    cpi_current: Annotated[float, Field(gt=0)] | None = Field(
        default=None, description="Consumer price index (points) now, same base."
    )
    general_cost_rate: Annotated[float, Field(ge=0, le=0.03, json_schema_extra=RATIO)] | None = (
        Field(
            default=None,
            description="Flat yearly rate of general cost increases the landlord may claim, "
            "if known (needs basis_date).",
        )
    )
    language: Literal["fr", "de", "it", "en"] = Field(
        default="fr", description="Language of the letter."
    )
    tenant_name: Annotated[str, Field(max_length=200)] | None = None
    landlord_name: Annotated[str, Field(max_length=200)] | None = None
    property_address: Annotated[str, Field(max_length=300)] | None = None

    @model_validator(mode="after")
    def _needs_a_basis(self) -> RentRequest:
        if self.basis_rate is None and self.basis_date is None:
            raise ValueError("give basis_rate or basis_date (when the rent was last fixed)")
        if (self.cpi_basis is None) != (self.cpi_current is None):
            raise ValueError("give both cpi_basis and cpi_current, or neither")
        if self.general_cost_rate is not None and self.basis_date is None:
            raise ValueError("general_cost_rate needs basis_date (to count the months)")
        return self


# --------------------------------------------------------------------------- rates


class RatesInput(BaseModel):
    """Takes the whole skill input; only the dates and the basis rate matter."""

    model_config = ConfigDict(extra="ignore")
    basis_rate: float | None = None
    basis_date: LenientDate | None = None
    date: LenientDate | None = None


class ReferenceRates(BaseModel):
    basis_rate: float = Field(json_schema_extra=RATIO)
    basis_from_table: bool = Field(description="True when read from the table at basis_date.")
    current_rate: float = Field(json_schema_extra=RATIO)
    current_since: dt.date
    date: dt.date
    checked_on: dt.date
    notes: list[str] = Field(default_factory=list)
    sources: list[Source]


def _rate_at(day: dt.date) -> tuple[Decimal, dt.date, list[str]]:
    if day < REFERENCE_RATE.first_day:
        raise ToolError(
            f"No reference rate before {REFERENCE_RATE.first_day} (cantonal mortgage rates "
            "applied then): give the rate stated in the lease as basis_rate."
        )
    rule = REFERENCE_RATE.at(day)
    return rule.value, rule.start, rule.notes


def reference_rates(params: RatesInput) -> ReferenceRates:
    day = params.date or dt.date.today()
    current, since, notes = _rate_at(day)
    if params.basis_rate is not None:
        basis, from_table = dec(params.basis_rate), False
        if params.basis_date is not None:
            table, _, _ = _rate_at(params.basis_date)
            if table != basis:
                notes.append(
                    f"The rate given ({basis * 100:.2f} %) differs from the reference rate on "
                    f"{params.basis_date} ({table * 100:.2f} %); the rate given is used, as "
                    "the lease or the last rent notice is what counts."
                )
    else:
        assert params.basis_date is not None
        basis, _, _ = _rate_at(params.basis_date)
        from_table = True
        notes.append(
            f"Basis rate read from the table on {params.basis_date}: check it against the "
            "lease or the last rent notice, which may state another rate."
        )
    return ReferenceRates(
        basis_rate=float(basis),
        basis_from_table=from_table,
        current_rate=float(current),
        current_since=since,
        date=day,
        checked_on=CHECKED_ON,
        notes=notes,
        sources=[BWO, BWO_FAQ, OBLF],
    )


# --------------------------------------------------------------------------- adjustment


class AdjustInput(BaseModel):
    request: RentRequest
    rates: ReferenceRates


class Component(BaseModel):
    item: str
    rate: float = Field(json_schema_extra=RATIO)
    amount: float = Field(description="Monthly amount in CHF (negative: lower rent).")


class RentResult(BaseModel):
    net_rent: float
    basis_rate: float = Field(json_schema_extra=RATIO)
    current_rate: float = Field(json_schema_extra=RATIO)
    current_since: dt.date
    quarter_points: int = Field(description="Change of the reference rate in 0.25 points.")
    components: list[Component]
    total_change: float = Field(json_schema_extra=RATIO)
    change_amount: float = Field(description="Monthly change in CHF (negative: reduction).")
    new_rent: float
    direction: Literal["reduction", "increase", "none"]
    result: float = Field(description="New net rent per month.")
    display: str
    assumptions: list[str]


def _months(start: dt.date, end: dt.date) -> int:
    return max(0, (end.year - start.year) * 12 + end.month - start.month)


def rate_effect(steps: int) -> Fraction:
    """Rent change allowed by `steps` quarter points (negative steps: a reduction)."""
    up = Fraction(3, 100) * abs(steps)
    return up if steps >= 0 else 1 / (1 + up) - 1


def adjust(params: AdjustInput) -> RentResult:
    req, r = params.request, params.rates
    basis, current = dec(r.basis_rate), dec(r.current_rate)
    for label, value in (("basis", basis), ("current", current)):
        if value % QUARTER:
            raise ToolError(
                f"The {label} reference rate {value * 100} % is not a multiple of 0.25."
            )
    steps = int((current - basis) / QUARTER)
    notes = list(r.notes)
    rent = dec(req.net_rent)

    effect = rate_effect(steps)
    components = [
        Component(
            item=f"Reference rate {basis * 100:.2f} % -> {current * 100:.2f} % (OBLF art. 13)",
            rate=float(effect),
            amount=money(rent * Decimal(effect.numerator) / Decimal(effect.denominator)),
        )
    ]
    total = effect
    if req.cpi_basis is not None and req.cpi_current is not None:
        inflation = Fraction(2, 5) * (exact(req.cpi_current) / exact(req.cpi_basis) - 1)
        total += inflation
        components.append(
            Component(
                item=f"Inflation: 40 % of the CPI change {req.cpi_basis} -> {req.cpi_current} "
                "(OBLF art. 16)",
                rate=float(inflation),
                amount=money(rent * Decimal(inflation.numerator) / Decimal(inflation.denominator)),
            )
        )
    else:
        notes.append(
            "Inflation not included (CPI not given): the landlord may offset a reduction with "
            "up to 40 % of the CPI rise since the rent was fixed (OBLF art. 16)."
        )
    if req.general_cost_rate is not None and req.basis_date is not None:
        months = _months(req.basis_date, r.date)
        costs = exact(req.general_cost_rate) * months / 12
        total += costs
        components.append(
            Component(
                item=f"General cost increases: {req.general_cost_rate * 100:g} % a year over "
                f"{months} months",
                rate=float(costs),
                amount=money(rent * Decimal(costs.numerator) / Decimal(costs.denominator)),
            )
        )
    else:
        notes.append(
            "General cost increases (maintenance, fees, insurance) not included: the landlord "
            "may claim them if justified."
        )

    change = rent * Decimal(total.numerator) / Decimal(total.denominator)
    new = rent + change
    direction: Literal["reduction", "increase", "none"] = (
        "none" if cents(change) == 0 else ("reduction" if change < 0 else "increase")
    )
    if len(components) > 1:
        notes.append("The partial changes are added, as rent calculators do.")
    notes.append(
        "Net rent only: heating and other charges billed separately do not change. The "
        "landlord may also argue that the rent is within local usual rents or does not give "
        "an excessive return."
    )
    if direction == "reduction":
        notes.append(
            "Ask in writing, preferably by registered letter, for the next termination date. "
            "The landlord has 30 days to answer; then the tenant may go to the conciliation "
            "authority within 30 days (CO art. 270a)."
        )
    elif direction == "increase":
        notes.append(
            "An increase must be notified on the canton's official form, at least 10 days "
            "before the notice period starts, for the next termination date; it can be "
            "contested within 30 days (CO art. 269d and 270b)."
        )
    return RentResult(
        net_rent=money(rent),
        basis_rate=float(basis),
        current_rate=float(current),
        current_since=r.current_since,
        quarter_points=steps,
        components=components,
        total_change=float(total),
        change_amount=money(change),
        new_rent=money(new),
        direction=direction,
        result=money(new),
        display=display(cents(new)),
        assumptions=notes,
    )


# --------------------------------------------------------------------------- verification


class VerifyInput(BaseModel):
    request: RentRequest
    rates: ReferenceRates
    computed: RentResult


def verify(params: VerifyInput) -> Verification:
    """Recompute from the rates with fractions: count quarter points by division, apply the
    reduction as a division of the rent instead of a percentage."""
    req, r, c = params.request, params.rates, params.computed
    rent = exact(req.net_rent)
    n = (exact(r.current_rate) - exact(r.basis_rate)) * 400  # quarter points
    by_rate = rent * (1 + Fraction(3, 100) * n) if n >= 0 else rent / (1 - Fraction(3, 100) * n)
    other = Fraction(0)
    if req.cpi_basis is not None and req.cpi_current is not None:
        other += (exact(req.cpi_current) - exact(req.cpi_basis)) / exact(req.cpi_basis) * 4 / 10
    if req.general_cost_rate is not None and req.basis_date is not None:
        months = (r.date.year - req.basis_date.year) * 12 + r.date.month - req.basis_date.month
        other += exact(req.general_cost_rate) * max(months, 0) / 12
    new = by_rate + rent * other
    return verification(
        [
            check("new_rent", new, c.new_rent, HALF_CENTIME),
            check("change_amount", new - rent, c.change_amount, HALF_CENTIME),
        ],
        "independent recomputation with exact fractions",
    )


# --------------------------------------------------------------------------- letter

# Fixed sentences per language; Python fills them with the computed figures.
_TEXT: dict[str, dict[str, str]] = {
    "fr": {
        "delivery": "Recommandé",
        "subject": "Demande de baisse de loyer",
        "salutation": "Madame, Monsieur,",
        "basis": "Mon loyer net actuel de {rent} par mois est fondé sur un taux hypothécaire de "
        "référence de {basis}. Depuis le {since}, ce taux est de {current} (Office fédéral "
        "du logement).",
        "ask": "En vertu de l’art. 270a CO et de l’art. 13 de l’ordonnance sur le bail à loyer "
        "(OBLF), je vous demande de réduire mon loyer net de {pct}, soit {change} par mois, à "
        "{new} par mois, pour le prochain terme de résiliation.",
        "inflation": "Ce calcul tient compte du renchérissement à hauteur de 40 % (art. 16 OBLF).",
        "costs": "Il tient compte d’une hausse générale des coûts de {cost} par an.",
        "answer": "Je vous remercie de votre réponse écrite dans les 30 jours.",
        "closing": "Veuillez agréer, Madame, Monsieur, mes salutations distinguées.",
    },
    "de": {
        "delivery": "Einschreiben",
        "subject": "Gesuch um Herabsetzung des Mietzinses",
        "salutation": "Sehr geehrte Damen und Herren",
        "basis": "Mein aktueller Nettomietzins von {rent} pro Monat beruht auf einem "
        "hypothekarischen Referenzzinssatz von {basis}. Seit dem {since} beträgt dieser Satz "
        "{current} (Bundesamt für Wohnungswesen).",
        "ask": "Gestützt auf Art. 270a OR und Art. 13 der Verordnung über die Miete (VMWG) "
        "ersuche ich Sie, meinen Nettomietzins auf den nächsten Kündigungstermin um {pct}, das "
        "heisst um {change} pro Monat, auf {new} pro Monat herabzusetzen.",
        "inflation": "Diese Berechnung berücksichtigt die Teuerung zu 40 % (Art. 16 VMWG).",
        "costs": "Sie berücksichtigt allgemeine Kostensteigerungen von {cost} pro Jahr.",
        "answer": "Für Ihre schriftliche Antwort innert 30 Tagen danke ich Ihnen.",
        "closing": "Freundliche Grüsse",
    },
    "it": {
        "delivery": "Raccomandata",
        "subject": "Domanda di riduzione della pigione",
        "salutation": "Gentili Signore e Signori,",
        "basis": "La mia attuale pigione netta di {rent} al mese si basa su un tasso d’interesse "
        "ipotecario di riferimento del {basis}. Dal {since} questo tasso è del {current} "
        "(Ufficio federale delle abitazioni).",
        "ask": "In virtù dell’art. 270a CO e dell’art. 13 dell’ordinanza sulla locazione (OLAL), "
        "vi chiedo di ridurre la mia pigione netta del {pct}, ossia di {change} al mese, a "
        "{new} al mese, per la prossima scadenza di disdetta.",
        "inflation": "Il calcolo tiene conto del rincaro nella misura del 40 % (art. 16 OLAL).",
        "costs": "Tiene conto di un aumento generale dei costi del {cost} all’anno.",
        "answer": "Vi ringrazio per la vostra risposta scritta entro 30 giorni.",
        "closing": "Distinti saluti",
    },
    "en": {
        "delivery": "Registered mail",
        "subject": "Request for a rent reduction",
        "salutation": "Dear Sir or Madam,",
        "basis": "My current net rent of {rent} a month is based on a reference mortgage rate "
        "of {basis}. Since {since}, this rate has been {current} (Federal Office for Housing).",
        "ask": "Under art. 270a CO and art. 13 of the Ordinance on the Lease of Residential and "
        "Commercial Property (OBLF), I ask you to reduce my net rent by {pct}, i.e. {change} a "
        "month, to {new} a month, as of the next termination date.",
        "inflation": "This calculation passes on 40 % of inflation (art. 16 OBLF).",
        "costs": "It allows for general cost increases of {cost} a year.",
        "answer": "I look forward to your written answer within 30 days.",
        "closing": "Yours faithfully,",
    },
}  # fmt: skip

_BLANKS: dict[str, tuple[str, str, str, str]] = {
    "fr": ("[Votre nom]", "[Adresse du logement]", "[Bailleur ou gérance]", "[Lieu]"),
    "de": ("[Ihr Name]", "[Adresse der Wohnung]", "[Vermieter oder Verwaltung]", "[Ort]"),
    "it": (
        "[Il vostro nome]",
        "[Indirizzo dell’abitazione]",
        "[Locatore o amministrazione]",
        "[Luogo]",
    ),
    "en": ("[Your name]", "[Address of the flat]", "[Landlord or agency]", "[Place]"),
}


class LetterInput(BaseModel):
    request: RentRequest
    computed: RentResult


class RentLetter(BaseModel):
    language: str
    applicable: bool = Field(description="False when the rules give no reduction to ask for.")
    letter: Letter | None = Field(description="The letter, ready for letters.render_pdf.")
    text: str | None
    blanks: list[str] = Field(description="Placeholders the person must fill in.")
    notes: list[str]


def _pct(ratio: float, lang: str = "en") -> str:
    text = f"{abs(Decimal(str(ratio)) * 100):.2f} %"
    return text if lang == "en" else text.replace(".", ",")


def letter(params: LetterInput) -> RentLetter:
    req, c = params.request, params.computed
    lang = req.language
    if c.direction != "reduction":
        return RentLetter(
            language=lang,
            applicable=False,
            letter=None,
            text=None,
            blanks=[],
            notes=["No reduction follows from the figures, so no request letter is drafted."],
        )
    t = _TEXT[lang]
    blank_tenant, blank_address, blank_landlord, blank_place = _BLANKS[lang]
    values = {
        "rent": amount(c.net_rent),
        "basis": _pct(c.basis_rate, lang),
        "current": _pct(c.current_rate, lang),
        "since": f"{c.current_since:%d.%m.%Y}" if lang != "en" else f"{c.current_since:%d %B %Y}",
        "pct": _pct(c.total_change, lang),
        "change": amount(abs(c.change_amount)),
        "new": amount(c.new_rent),
    }
    ask = t["ask"].format(**values)
    extra = []
    if req.cpi_basis is not None:
        extra.append(t["inflation"])
    if req.general_cost_rate is not None:
        extra.append(t["costs"].format(cost=_pct(req.general_cost_rate, lang)))
    tenant = req.tenant_name or blank_tenant
    address = [req.property_address or blank_address]
    out = Letter(
        language=lang,
        sender=Party(name=tenant, address=address),
        recipient=Party(name=req.landlord_name or blank_landlord, address=[]),
        place=blank_place,
        date=dt.date.today(),
        delivery=t["delivery"],
        subject=t["subject"],
        salutation=t["salutation"],
        paragraphs=[t["basis"].format(**values), " ".join([ask, *extra]), t["answer"]],
        closing=t["closing"],
        signatories=[tenant],
    )
    text = out.text()
    blanks = [b for b in (blank_tenant, blank_address, blank_landlord, blank_place) if b in text]
    return RentLetter(
        language=lang,
        applicable=True,
        letter=out,
        text=text,
        blanks=blanks,
        notes=[
            "Fixed sentences filled by Python; the figures come from the computation. Check "
            "the basis rate against the lease before sending. This is not legal advice: a "
            "tenants' association or the conciliation authority can check a specific case."
        ],
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "rent.reference_rates",
        description="Swiss reference mortgage rate (BWO/OFL) at the date a rent was fixed and "
        "at a later date, from a pinned table of every change since 2008.",
        kind=ValueKind.RETRIEVED,
    )(reference_rates)
    registry.tool(
        "rent.adjust",
        description="Rent change allowed by the reference rate (OBLF art. 13), optionally with "
        "40 % of inflation (art. 16) and general cost increases.",
    )(adjust)
    registry.tool(
        "rent.verify",
        description="Recompute a rent.adjust result independently with exact fractions.",
        kind=ValueKind.VALIDATED,
    )(verify)
    registry.tool(
        "rent.letter",
        description="Fill a fixed rent-reduction request letter (fr/de/it/en) with the computed "
        "figures, as a Letter ready for PDF; no model involved.",
    )(letter)
