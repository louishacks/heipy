"""Fixed letter templates in French, German, Italian and English.

Each template takes typed inputs (what the person confirmed, or figures a tool computed) and
returns a `Letter` plus notes for the person. No model writes these sentences, and no legal
figure is computed here: amounts, interest and dates come in as inputs, totals are exact sums.

- `payment_reminder`: three levels (reminder, formal notice under art. 102 al. 1 CO with
  default interest under art. 104 al. 1 CO, last notice before debt collection).
- `lease_termination`: notice of a tenant to the landlord (written form, art. 266l al. 1 CO;
  consent of the spouse or registered partner for the family home, art. 266m CO).

Skill-specific letters (for example the rent reduction request of `swiss-rent-adjustment`)
are built by their skills and rendered with the same `Letter` model.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from stdnum import iban as iban_check

from peritus.letters import Language, Letter, Party, amount, long_date

COMMON: dict[str, dict[str, str]] = {
    "fr": {"salutation": "Madame, Monsieur,", "registered": "Recommandé", "enclosures": "Annexes"},
    "de": {"salutation": "Sehr geehrte Damen und Herren", "registered": "Einschreiben",
           "enclosures": "Beilagen"},
    "it": {"salutation": "Gentili Signore e Signori,", "registered": "Raccomandata",
           "enclosures": "Allegati"},
    "en": {"salutation": "Dear Sir or Madam,", "registered": "Registered mail",
           "enclosures": "Enclosures"},
}  # fmt: skip


class Output(BaseModel):
    letter: Letter
    notes: list[str]


# --------------------------------------------------------------------------- reminder

REMINDER: dict[str, dict[str, Any]] = {
    "fr": {
        "subject": ["Rappel – facture n° {invoice} du {invoice_date}",
                    "Deuxième rappel – mise en demeure – facture n° {invoice} du {invoice_date}",
                    "Dernier rappel avant poursuite – facture n° {invoice} du {invoice_date}"],
        "open": ["Sauf erreur de notre part, votre paiement de {amount} relatif à la facture "
                 "n° {invoice} du {invoice_date}, échue le {due_date}, ne nous est pas encore "
                 "parvenu.",
                 "Malgré notre rappel, votre paiement de {amount} relatif à la facture "
                 "n° {invoice} du {invoice_date}, échue le {due_date}, ne nous est pas encore "
                 "parvenu.",
                 "Malgré nos rappels, votre paiement de {amount} relatif à la facture "
                 "n° {invoice} du {invoice_date}, échue le {due_date}, ne nous est toujours pas "
                 "parvenu."],
        "ask": ["Nous vous prions de bien vouloir régler ce montant d’ici au {pay_by}. Si votre "
                "paiement a croisé ce courrier, veuillez ne pas tenir compte de ce rappel.",
                "Par la présente, nous vous mettons en demeure (art. 102 al. 1 CO) de payer ce "
                "montant d’ici au {pay_by}.",
                "Nous vous accordons un dernier délai au {pay_by}. À défaut de paiement dans ce "
                "délai, nous introduirons une poursuite sans autre avis."],
        "interest": "Conformément à l’art. 104 al. 1 CO, un intérêt moratoire de 5 % l’an est "
                    "dû dès le {interest_from}.",
        "interest_amount": "Au {date}, il s’élève à {interest}.",
        "fees": "Frais de rappel : {fees}.",
        "total": "Montant total dû : {total}.",
        "pay": "Coordonnées de paiement : IBAN {iban}, bénéficiaire {creditor}{reference}.",
        "reference": ", référence {reference}",
        "closing": "Nous vous prions d’agréer, Madame, Monsieur, nos salutations distinguées.",
        "qr": "Bulletin de versement QR",
    },
    "de": {
        "subject": ["Zahlungserinnerung – Rechnung Nr. {invoice} vom {invoice_date}",
                    "2. Mahnung – Rechnung Nr. {invoice} vom {invoice_date}",
                    "Letzte Mahnung vor Betreibung – Rechnung Nr. {invoice} vom {invoice_date}"],
        "open": ["Gemäss unseren Unterlagen ist Ihre Zahlung von {amount} für die Rechnung "
                 "Nr. {invoice} vom {invoice_date}, fällig am {due_date}, noch nicht bei uns "
                 "eingegangen.",
                 "Trotz unserer Zahlungserinnerung ist Ihre Zahlung von {amount} für die "
                 "Rechnung Nr. {invoice} vom {invoice_date}, fällig am {due_date}, noch nicht "
                 "bei uns eingegangen.",
                 "Trotz unserer Mahnungen ist Ihre Zahlung von {amount} für die Rechnung "
                 "Nr. {invoice} vom {invoice_date}, fällig am {due_date}, immer noch nicht bei "
                 "uns eingegangen."],
        "ask": ["Wir bitten Sie, den Betrag bis zum {pay_by} zu überweisen. Sollte sich Ihre "
                "Zahlung mit diesem Schreiben gekreuzt haben, betrachten Sie diese Erinnerung "
                "bitte als gegenstandslos.",
                "Wir mahnen Sie hiermit (Art. 102 Abs. 1 OR) und fordern Sie auf, den Betrag "
                "bis zum {pay_by} zu bezahlen.",
                "Wir setzen Ihnen eine letzte Frist bis zum {pay_by}. Erfolgt die Zahlung nicht "
                "innert dieser Frist, leiten wir ohne weitere Mitteilung die Betreibung ein."],
        "interest": "Gemäss Art. 104 Abs. 1 OR schulden Sie ab dem {interest_from} einen "
                    "Verzugszins von 5 % pro Jahr.",
        "interest_amount": "Per {date} beträgt er {interest}.",
        "fees": "Mahngebühr: {fees}.",
        "total": "Total geschuldeter Betrag: {total}.",
        "pay": "Zahlungsverbindung: IBAN {iban}, zugunsten von {creditor}{reference}.",
        "reference": ", Referenz {reference}",
        "closing": "Freundliche Grüsse",
        "qr": "QR-Einzahlungsschein",
    },
    "it": {
        "subject": ["Sollecito di pagamento – fattura n. {invoice} del {invoice_date}",
                    "Secondo sollecito – messa in mora – fattura n. {invoice} del {invoice_date}",
                    "Ultimo sollecito prima dell’esecuzione – fattura n. {invoice} del "
                    "{invoice_date}"],
        "open": ["Salvo errore da parte nostra, il vostro pagamento di {amount} relativo alla "
                 "fattura n. {invoice} del {invoice_date}, scaduta il {due_date}, non ci è "
                 "ancora pervenuto.",
                 "Nonostante il nostro sollecito, il vostro pagamento di {amount} relativo alla "
                 "fattura n. {invoice} del {invoice_date}, scaduta il {due_date}, non ci è "
                 "ancora pervenuto.",
                 "Malgrado i nostri solleciti, il vostro pagamento di {amount} relativo alla "
                 "fattura n. {invoice} del {invoice_date}, scaduta il {due_date}, non ci è "
                 "tuttora pervenuto."],
        "ask": ["Vi preghiamo di saldare tale importo entro il {pay_by}. Qualora il pagamento "
                "si fosse incrociato con la presente, vogliate considerare nullo questo "
                "sollecito.",
                "Con la presente vi costituiamo in mora (art. 102 cpv. 1 CO) e vi invitiamo a "
                "pagare tale importo entro il {pay_by}.",
                "Vi concediamo un ultimo termine fino al {pay_by}. In mancanza di pagamento "
                "entro tale termine, avvieremo una procedura esecutiva senza ulteriore avviso."],
        "interest": "Ai sensi dell’art. 104 cpv. 1 CO, dal {interest_from} è dovuto un interesse "
                    "di mora del 5 % annuo.",
        "interest_amount": "Al {date} esso ammonta a {interest}.",
        "fees": "Spese di sollecito: {fees}.",
        "total": "Importo totale dovuto: {total}.",
        "pay": "Coordinate di pagamento: IBAN {iban}, a favore di {creditor}{reference}.",
        "reference": ", riferimento {reference}",
        "closing": "Distinti saluti",
        "qr": "Polizza di versamento QR",
    },
    "en": {
        "subject": ["Payment reminder – invoice no. {invoice} of {invoice_date}",
                    "Second reminder – formal notice – invoice no. {invoice} of {invoice_date}",
                    "Final reminder before debt collection – invoice no. {invoice} of "
                    "{invoice_date}"],
        "open": ["According to our records, your payment of {amount} for invoice no. {invoice} "
                 "of {invoice_date}, due on {due_date}, has not yet been received.",
                 "Despite our reminder, your payment of {amount} for invoice no. {invoice} of "
                 "{invoice_date}, due on {due_date}, has not yet been received.",
                 "Despite our reminders, your payment of {amount} for invoice no. {invoice} of "
                 "{invoice_date}, due on {due_date}, has still not been received."],
        "ask": ["Please pay this amount by {pay_by}. If your payment has crossed with this "
                "letter, please disregard this reminder.",
                "We hereby give you formal notice of default (Art. 102 para. 1 CO) and ask you "
                "to pay this amount by {pay_by}.",
                "We grant you a final deadline of {pay_by}. If payment is not received by then, "
                "we will start debt collection proceedings without further notice."],
        "interest": "Under Art. 104 para. 1 CO, default interest of 5 % per year is due from "
                    "{interest_from}.",
        "interest_amount": "As of {date}, it amounts to {interest}.",
        "fees": "Reminder fee: {fees}.",
        "total": "Total amount due: {total}.",
        "pay": "Payment details: IBAN {iban}, in favour of {creditor}{reference}.",
        "reference": ", reference {reference}",
        "closing": "Yours faithfully,",
        "qr": "QR-bill",
    },
}  # fmt: skip


class ReminderInput(BaseModel):
    language: Language = "fr"
    creditor: Party
    debtor: Party
    place: str = Field(min_length=1, max_length=80)
    date: dt.date
    level: Literal[1, 2, 3] = 1
    invoice: str = Field(min_length=1, max_length=40)
    invoice_date: dt.date
    due_date: dt.date
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    currency: Literal["CHF", "EUR"] = "CHF"
    pay_by: dt.date
    interest_from: dt.date | None = Field(
        default=None, description="Claim 5 % default interest (art. 104 al. 1 CO) from this day"
    )
    interest: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2,
        description="Interest accrued at the letter's date, computed by a tool",
    )  # fmt: skip
    fees: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    iban: str | None = None
    reference: str | None = Field(default=None, max_length=40)
    qr_bill_enclosed: bool = False
    signatories: list[str] = Field(default_factory=list, max_length=4)

    @field_validator("iban")
    @classmethod
    def _iban(cls, v: str | None) -> str | None:
        return iban_check.format(iban_check.validate(v)) if v else None


def payment_reminder(p: ReminderInput) -> Output:
    t, c = REMINDER[p.language], COMMON[p.language]
    if p.pay_by <= p.date:
        raise ValueError("pay_by must be after the letter's date")
    if p.interest is not None and p.interest_from is None:
        raise ValueError("interest needs interest_from")

    def d(day: dt.date) -> str:
        return long_date(day, p.language)

    values = {
        "invoice": p.invoice,
        "invoice_date": d(p.invoice_date),
        "due_date": d(p.due_date),
        "amount": amount(p.amount, p.currency),
        "pay_by": d(p.pay_by),
    }
    i = p.level - 1
    paragraphs = [t["open"][i].format(**values), t["ask"][i].format(**values)]
    claims = []
    if p.interest_from is not None and p.level >= 2:
        line = t["interest"].format(interest_from=d(p.interest_from))
        if p.interest is not None:
            line += " " + t["interest_amount"].format(
                date=d(p.date), interest=amount(p.interest, p.currency)
            )
        claims.append(line)
    if p.fees:
        claims.append(t["fees"].format(fees=amount(p.fees, p.currency)))
    claimed = p.interest if (p.level >= 2 and p.interest is not None) else Decimal(0)
    extra = claimed + (p.fees or Decimal(0))
    if extra:
        claims.append(t["total"].format(total=amount(p.amount + extra, p.currency)))
    if claims:
        paragraphs.append(" ".join(claims))
    if p.iban:
        ref = t["reference"].format(reference=p.reference) if p.reference else ""
        paragraphs.append(t["pay"].format(iban=p.iban, creditor=p.creditor.name, reference=ref))
    notes = []
    if p.fees:
        notes.append("Reminder fees are owed only if the contract or the general terms provide "
                     "for them.")  # fmt: skip
    if p.interest_from is not None and p.level == 1:
        notes.append("Default interest is claimed from level 2 (formal notice) on.")
    if p.level == 3:
        notes.append("Debt collection (poursuite / Betreibung) is requested from the debt "
                     "collection office of the debtor's domicile.")  # fmt: skip
    letter = Letter(
        language=p.language,
        sender=p.creditor,
        recipient=p.debtor,
        place=p.place,
        date=p.date,
        delivery=c["registered"] if p.level >= 2 else None,
        subject=t["subject"][i].format(**values),
        salutation=c["salutation"],
        paragraphs=paragraphs,
        closing=t["closing"],
        signatories=p.signatories or [p.creditor.name],
        enclosures=[t["qr"]] if p.qr_bill_enclosed else [],
        enclosures_label=c["enclosures"],
    )
    return Output(letter=letter, notes=notes)


# --------------------------------------------------------------------------- termination

# Index 0: one tenant, 1: several tenants.
TERMINATION: dict[str, dict[str, Any]] = {
    "fr": {
        "subject": "Résiliation du bail – {property}",
        "notice": ["Par la présente, je résilie par écrit (art. 266l al. 1 CO) le bail à loyer "
                   "portant sur {property} pour le {end}.",
                   "Par la présente, nous résilions par écrit (art. 266l al. 1 CO) le bail à "
                   "loyer portant sur {property} pour le {end}."],
        "confirm": ["Je vous prie de me confirmer par écrit la réception de cette résiliation.",
                    "Nous vous prions de nous confirmer par écrit la réception de cette "
                    "résiliation."],
        "handover": ["Je vous propose de convenir d’une date pour l’état des lieux de sortie et "
                     "la remise des clés.",
                     "Nous vous proposons de convenir d’une date pour l’état des lieux de sortie "
                     "et la remise des clés."],
        "family": "Le logement loué servant de logement à la famille, {spouse} donne son "
                  "consentement exprès à cette résiliation et cosigne la présente lettre "
                  "(art. 266m CO).",
        "forward": ["Mon adresse après le déménagement : {address}.",
                    "Notre adresse après le déménagement : {address}."],
        "closing": ["Je vous prie d’agréer, Madame, Monsieur, mes salutations distinguées.",
                    "Nous vous prions d’agréer, Madame, Monsieur, nos salutations distinguées."],
    },
    "de": {
        "subject": "Kündigung des Mietvertrags – {property}",
        "notice": ["Hiermit kündige ich schriftlich (Art. 266l Abs. 1 OR) den Mietvertrag für "
                   "{property} auf den {end}.",
                   "Hiermit kündigen wir schriftlich (Art. 266l Abs. 1 OR) den Mietvertrag für "
                   "{property} auf den {end}."],
        "confirm": ["Bitte bestätigen Sie mir den Erhalt dieser Kündigung schriftlich.",
                    "Bitte bestätigen Sie uns den Erhalt dieser Kündigung schriftlich."],
        "handover": ["Gerne vereinbare ich mit Ihnen einen Termin für die Wohnungsabnahme und "
                     "die Schlüsselrückgabe.",
                     "Gerne vereinbaren wir mit Ihnen einen Termin für die Wohnungsabnahme und "
                     "die Schlüsselrückgabe."],
        "family": "Da die Mietsache als Wohnung der Familie dient, stimmt {spouse} dieser "
                  "Kündigung ausdrücklich zu und unterzeichnet dieses Schreiben mit "
                  "(Art. 266m OR).",
        "forward": ["Meine Adresse nach dem Auszug: {address}.",
                    "Unsere Adresse nach dem Auszug: {address}."],
        "closing": ["Freundliche Grüsse", "Freundliche Grüsse"],
    },
    "it": {
        "subject": "Disdetta del contratto di locazione – {property}",
        "notice": ["Con la presente disdico per iscritto (art. 266l cpv. 1 CO) il contratto di "
                   "locazione relativo a {property} per il {end}.",
                   "Con la presente disdiciamo per iscritto (art. 266l cpv. 1 CO) il contratto "
                   "di locazione relativo a {property} per il {end}."],
        "confirm": ["Vi prego di confermarmi per iscritto la ricezione della presente disdetta.",
                    "Vi preghiamo di confermarci per iscritto la ricezione della presente "
                    "disdetta."],
        "handover": ["Propongo di concordare una data per la riconsegna dell’abitazione e delle "
                     "chiavi.",
                     "Proponiamo di concordare una data per la riconsegna dell’abitazione e "
                     "delle chiavi."],
        "family": "Poiché l’ente locato serve da abitazione familiare, {spouse} acconsente "
                  "espressamente alla presente disdetta e cofirma la lettera (art. 266m CO).",
        "forward": ["Il mio indirizzo dopo il trasloco: {address}.",
                    "Il nostro indirizzo dopo il trasloco: {address}."],
        "closing": ["Distinti saluti", "Distinti saluti"],
    },
    "en": {
        "subject": "Termination of the lease – {property}",
        "notice": ["I hereby give written notice (Art. 266l para. 1 CO) terminating the lease "
                   "of {property}, effective {end}.",
                   "We hereby give written notice (Art. 266l para. 1 CO) terminating the lease "
                   "of {property}, effective {end}."],
        "confirm": ["Please confirm receipt of this notice to me in writing.",
                    "Please confirm receipt of this notice to us in writing."],
        "handover": ["I would like to arrange a date for the handover inspection and the return "
                     "of the keys.",
                     "We would like to arrange a date for the handover inspection and the "
                     "return of the keys."],
        "family": "As the leased property is the family home, {spouse} expressly consents to "
                  "this termination and co-signs this letter (Art. 266m CO).",
        "forward": ["My address after moving out: {address}.",
                    "Our address after moving out: {address}."],
        "closing": ["Yours faithfully,", "Yours faithfully,"],
    },
}  # fmt: skip


AND = {"fr": " et ", "de": " und ", "it": " e ", "en": " and "}


class TerminationInput(BaseModel):
    language: Language = "fr"
    tenants: list[str] = Field(min_length=1, max_length=3, description="Every tenant who signed")
    tenant_address: list[str] = Field(min_length=1, max_length=5)
    landlord: Party
    place: str = Field(min_length=1, max_length=80)
    date: dt.date
    property: str = Field(min_length=1, max_length=200, description="e.g. the 3.5-room flat, …")
    end_date: dt.date
    family_home: bool = False
    spouse: str | None = Field(default=None, max_length=120)
    forwarding_address: str | None = Field(default=None, max_length=200)


def lease_termination(p: TerminationInput) -> Output:
    t, c = TERMINATION[p.language], COMMON[p.language]
    if p.end_date <= p.date:
        raise ValueError("end_date must be after the letter's date")
    if p.family_home and not p.spouse:
        raise ValueError("family_home needs the name of the spouse or registered partner")
    n = 0 if len(p.tenants) == 1 else 1
    paragraphs = [
        t["notice"][n].format(property=p.property, end=long_date(p.end_date, p.language)),
        t["confirm"][n],
        t["handover"][n],
    ]
    signatories = list(p.tenants)
    if p.family_home and p.spouse and p.spouse not in p.tenants:
        # A spouse who is not a party to the lease consents and co-signs (art. 266m CO).
        paragraphs.insert(1, t["family"].format(spouse=p.spouse))
        signatories.append(p.spouse)
    if p.forwarding_address:
        paragraphs.append(t["forward"][n].format(address=p.forwarding_address))
    letter = Letter(
        language=p.language,
        sender=Party(name=AND[p.language].join(p.tenants), address=p.tenant_address),
        recipient=p.landlord,
        place=p.place,
        date=p.date,
        delivery=c["registered"],
        subject=t["subject"].format(property=p.property),
        salutation=c["salutation"],
        paragraphs=paragraphs,
        closing=t["closing"][n],
        signatories=signatories,
        enclosures_label=c["enclosures"],
    )
    notes = [
        "Check the end date: for a dwelling, three months' notice for the local term or, "
        "failing one, the end of a three-month lease period (art. 266c CO), unless the lease "
        "sets a longer period or other terms; a notice that misses the period or the term "
        "takes effect at the next valid term (art. 266a al. 2 CO).",
        "The notice counts from the day the landlord receives it: send it by registered mail "
        "early enough.",
        "Every tenant named in the lease signs.",
    ]
    return Output(letter=letter, notes=notes)


# --------------------------------------------------------------------------- registry


class Template(BaseModel):
    name: str
    title: str
    input_model: type[BaseModel]
    build: Callable[[Any], Output]

    model_config = {"arbitrary_types_allowed": True}


TEMPLATES: dict[str, Template] = {
    t.name: t
    for t in (
        Template(name="payment-reminder", title="Payment reminder (3 levels)",
                 input_model=ReminderInput, build=payment_reminder),
        Template(name="lease-termination", title="Lease termination by the tenant",
                 input_model=TerminationInput, build=lease_termination),
    )
}  # fmt: skip


def build(name: str, values: dict[str, Any]) -> Output:
    """Validate the inputs of a template and build its letter (KeyError if unknown)."""
    template = TEMPLATES[name]
    return template.build(template.input_model.model_validate(values))
