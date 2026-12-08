"""Fixed letter templates in French, German, Italian and English.

Each template takes typed inputs (what the person confirmed, or figures a tool computed) and
returns a `Letter` plus notes for the person. No model writes these sentences, and no legal
figure is computed here: amounts, interest and dates come in as inputs, totals are exact sums.

- `payment_reminder`: three levels (reminder, formal notice under art. 102 al. 1 CO with
  default interest under art. 104 al. 1 CO, last notice before debt collection).
- `lease_termination`: notice of a tenant to the landlord (written form, art. 266l al. 1 CO;
  consent of the spouse or registered partner for the family home, art. 266m CO).
- `balance_confirmation`: a customer or supplier confirms a balance directly to the auditor
  (external confirmation), with the stated balance or blank.
- `limited_audit_report`: draft of the auditor's report to the general meeting after a limited
  audit (art. 729b CO), in the opinion the auditor chose.

Skill-specific letters (for example the rent reduction request of `swiss-rent-adjustment`)
are built by their skills and rendered with the same `Letter` model.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from decimal import Decimal
from typing import Annotated, Any, Literal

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


# --------------------------------------------------------------------------- confirmation

# A balance confirmation (external confirmation, ISA 505): the audited company signs the
# request, the auditor posts it, and the third party answers the auditor directly.
CONFIRMATION: dict[str, dict[str, Any]] = {
    "fr": {
        "subject": "Confirmation de solde au {balance_date}",
        "intro": "Dans le cadre de la révision de nos comptes annuels, notre organe de "
                 "révision, {auditor}, souhaite obtenir une confirmation directe de votre part.",
        "stated": {"receivable": "Selon nos livres, votre compte présente au {balance_date} un "
                                 "solde de {balance} en notre faveur.",
                   "payable": "Selon nos livres, votre compte présente au {balance_date} un "
                              "solde de {balance} en votre faveur."},
        "open": "Nous vous prions d’indiquer le solde de notre compte dans vos livres au "
                "{balance_date}.",
        "account": "Référence du compte : {account}.",
        "statement": "Un relevé des postes ouverts est joint.",
        "ask": "Veuillez compléter, signer et renvoyer la réponse ci-dessous directement à "
               "{auditor}, {auditor_address}, d’ici au {reply_by}.",
        "difference": "Si ce solde ne correspond pas à vos livres, veuillez indiquer le solde "
                      "selon vos livres et le détail de la différence.",
        "no_payment": "Cette demande n’est pas une demande de paiement.",
        "closing": "Nous vous remercions de votre collaboration et vous prions d’agréer, "
                   "Madame, Monsieur, nos salutations distinguées.",
        "reply": "Réponse à {auditor} – {company}, solde au {balance_date}",
        "agree": "[  ] Nous confirmons le solde de {balance} au {balance_date}.",
        "disagree": "[  ] Nous ne confirmons pas ce solde. Solde selon nos livres : "
                    "____________ (détail de la différence en annexe).",
        "fill": "Solde au {balance_date} selon nos livres : ____________ en faveur de "
                "____________ (détail en annexe).",
        "sign": "Lieu et date : ____________________   Timbre et signature : "
                "____________________",
        "statement_enclosure": "Relevé des postes ouverts",
    },
    "de": {
        "subject": "Saldobestätigung per {balance_date}",
        "intro": "Im Rahmen der Prüfung unserer Jahresrechnung möchte unsere Revisionsstelle, "
                 "{auditor}, eine direkte Bestätigung von Ihnen einholen.",
        "stated": {"receivable": "Gemäss unseren Büchern weist Ihr Konto per {balance_date} "
                                 "einen Saldo von {balance} zu unseren Gunsten aus.",
                   "payable": "Gemäss unseren Büchern weist Ihr Konto per {balance_date} "
                              "einen Saldo von {balance} zu Ihren Gunsten aus."},
        "open": "Bitte geben Sie uns den Saldo unseres Kontos in Ihren Büchern per "
                "{balance_date} an.",
        "account": "Kontoreferenz: {account}.",
        "statement": "Eine Liste der offenen Posten liegt bei.",
        "ask": "Bitte füllen Sie die untenstehende Antwort aus, unterzeichnen Sie sie und "
               "senden Sie sie bis zum {reply_by} direkt an {auditor}, {auditor_address}.",
        "difference": "Stimmt dieser Saldo nicht mit Ihren Büchern überein, geben Sie bitte den "
                      "Saldo gemäss Ihren Büchern und die Einzelheiten der Differenz an.",
        "no_payment": "Diese Anfrage ist keine Zahlungsaufforderung.",
        "closing": "Wir danken Ihnen für Ihre Mitwirkung. Freundliche Grüsse",
        "reply": "Antwort an {auditor} – {company}, Saldo per {balance_date}",
        "agree": "[  ] Wir bestätigen den Saldo von {balance} per {balance_date}.",
        "disagree": "[  ] Wir bestätigen diesen Saldo nicht. Saldo gemäss unseren Büchern: "
                    "____________ (Einzelheiten der Differenz in der Beilage).",
        "fill": "Saldo per {balance_date} gemäss unseren Büchern: ____________ zu Gunsten von "
                "____________ (Einzelheiten in der Beilage).",
        "sign": "Ort und Datum: ____________________   Stempel und Unterschrift: "
                "____________________",
        "statement_enclosure": "Liste der offenen Posten",
    },
    "it": {
        "subject": "Conferma del saldo al {balance_date}",
        "intro": "Nell’ambito della revisione del nostro conto annuale, il nostro ufficio di "
                 "revisione, {auditor}, desidera ottenere una conferma diretta da parte vostra.",
        "stated": {"receivable": "Secondo i nostri libri, il vostro conto presenta al "
                                 "{balance_date} un saldo di {balance} a nostro favore.",
                   "payable": "Secondo i nostri libri, il vostro conto presenta al "
                              "{balance_date} un saldo di {balance} a vostro favore."},
        "open": "Vi preghiamo di indicarci il saldo del nostro conto nei vostri libri al "
                "{balance_date}.",
        "account": "Riferimento del conto: {account}.",
        "statement": "Alleghiamo un estratto delle partite aperte.",
        "ask": "Vi preghiamo di completare, firmare e rinviare la risposta qui sotto "
               "direttamente a {auditor}, {auditor_address}, entro il {reply_by}.",
        "difference": "Se il saldo non corrisponde ai vostri libri, vogliate indicare il saldo "
                      "secondo i vostri libri e il dettaglio della differenza.",
        "no_payment": "La presente non è una richiesta di pagamento.",
        "closing": "Vi ringraziamo per la collaborazione. Distinti saluti",
        "reply": "Risposta a {auditor} – {company}, saldo al {balance_date}",
        "agree": "[  ] Confermiamo il saldo di {balance} al {balance_date}.",
        "disagree": "[  ] Non confermiamo questo saldo. Saldo secondo i nostri libri: "
                    "____________ (dettaglio della differenza in allegato).",
        "fill": "Saldo al {balance_date} secondo i nostri libri: ____________ a favore di "
                "____________ (dettaglio in allegato).",
        "sign": "Luogo e data: ____________________   Timbro e firma: ____________________",
        "statement_enclosure": "Estratto delle partite aperte",
    },
    "en": {
        "subject": "Balance confirmation as of {balance_date}",
        "intro": "As part of the audit of our annual accounts, our auditor, {auditor}, wishes "
                 "to obtain a confirmation directly from you.",
        "stated": {"receivable": "According to our books, your account showed a balance of "
                                 "{balance} in our favour as of {balance_date}.",
                   "payable": "According to our books, your account showed a balance of "
                              "{balance} in your favour as of {balance_date}."},
        "open": "Please state the balance of our account in your books as of {balance_date}.",
        "account": "Account reference: {account}.",
        "statement": "A statement of open items is enclosed.",
        "ask": "Please complete, sign and return the reply below directly to {auditor}, "
               "{auditor_address}, by {reply_by}.",
        "difference": "If this balance does not agree with your books, please state the "
                      "balance in your books and the details of the difference.",
        "no_payment": "This is not a request for payment.",
        "closing": "Thank you for your cooperation. Yours faithfully,",
        "reply": "Reply to {auditor} – {company}, balance as of {balance_date}",
        "agree": "[  ] We confirm the balance of {balance} as of {balance_date}.",
        "disagree": "[  ] We do not confirm this balance. Balance in our books: ____________ "
                    "(details of the difference enclosed).",
        "fill": "Balance as of {balance_date} in our books: ____________ in favour of "
                "____________ (details enclosed).",
        "sign": "Place and date: ____________________   Stamp and signature: "
                "____________________",
        "statement_enclosure": "Statement of open items",
    },
}  # fmt: skip


class ConfirmationInput(BaseModel):
    language: Language = "fr"
    company: Party = Field(description="The audited company, which signs the request")
    counterparty: Party = Field(description="The customer or supplier asked to confirm")
    auditor: Party = Field(description="The auditor, who receives the reply directly")
    place: str = Field(min_length=1, max_length=80)
    date: dt.date
    balance_date: dt.date
    kind: Literal["receivable", "payable"] = Field(
        default="receivable",
        description="receivable: the counterparty owes the company; payable: the company owes it",
    )
    balance: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2,
        description="Balance in the company's books; leave empty to ask for the balance (blank "
                    "confirmation)",
    )  # fmt: skip
    currency: Literal["CHF", "EUR", "USD"] = "CHF"
    account: str | None = Field(default=None, max_length=40, description="Customer or supplier no.")
    reply_by: dt.date
    statement_enclosed: bool = False
    signatories: list[str] = Field(default_factory=list, max_length=4)


def balance_confirmation(p: ConfirmationInput) -> Output:
    t, c = CONFIRMATION[p.language], COMMON[p.language]
    if p.balance_date > p.date:
        raise ValueError("balance_date must not be after the letter's date")
    if p.reply_by <= p.date:
        raise ValueError("reply_by must be after the letter's date")
    if not p.auditor.address:
        raise ValueError("the auditor's address is needed: the reply goes there directly")

    def d(day: dt.date) -> str:
        return long_date(day, p.language)

    values = {
        "balance_date": d(p.balance_date),
        "auditor": p.auditor.name,
        "auditor_address": ", ".join(p.auditor.address),
        "reply_by": d(p.reply_by),
        "company": p.company.name,
        "balance": amount(p.balance, p.currency) if p.balance is not None else "",
        "account": p.account or "",
    }
    first = [t["intro"].format(**values)]
    if p.balance is not None:
        first.append(t["stated"][p.kind].format(**values))
    else:
        first.append(t["open"].format(**values))
    if p.account:
        first.append(t["account"].format(**values))
    if p.statement_enclosed:
        first.append(t["statement"])
    ask = [t["ask"].format(**values)]
    if p.balance is not None:
        ask.append(t["difference"])
    if p.kind == "receivable":
        ask.append(t["no_payment"])
    reply = (
        [t["agree"].format(**values), t["disagree"]]
        if p.balance is not None
        else [t["fill"].format(**values)]
    )
    paragraphs = [" ".join(first), " ".join(ask)]
    notes = [
        "The auditor keeps control of the requests: the company signs, the auditor posts them "
        "and receives the replies directly (external confirmations, ISA 505).",
        "Without a reply by the deadline, the auditor sends a second request or performs "
        "alternative procedures (for example payments received after the balance date).",
    ]
    if p.balance is None:
        notes.append("A blank confirmation asks the counterparty for the balance: it gives "
                     "stronger evidence but usually fewer replies.")  # fmt: skip
    letter = Letter(
        language=p.language,
        sender=p.company,
        recipient=p.counterparty,
        place=p.place,
        date=p.date,
        subject=t["subject"].format(**values),
        salutation=c["salutation"],
        paragraphs=paragraphs,
        closing=t["closing"],
        signatories=p.signatories or [p.company.name],
        enclosures=[t["statement_enclosure"]] if p.statement_enclosed else [],
        enclosures_label=c["enclosures"],
        reply_form=[t["reply"].format(**values), *reply, t["sign"]],
    )
    return Output(letter=letter, notes=notes)


# --------------------------------------------------------------------------- limited audit

# Report of the auditor to the general meeting after a limited audit (art. 729b CO): nature of
# the audit, opinion on its result (art. 729a al. 1 CO), independence and any collaboration in
# the bookkeeping or other services (art. 729 al. 2 CO), the auditor in charge and their
# qualification. Index of each form: ag, gmbh, cooperative.
FORMS = ("ag", "gmbh", "cooperative")
LIMITED: dict[str, dict[str, Any]] = {
    "fr": {
        "subject": "Rapport de l’organe de révision sur le contrôle restreint",
        "meeting": {"ag": "À l’assemblée générale de la société {company}",
                    "gmbh": "À l’assemblée des associés de la société {company}",
                    "cooperative": "À l’assemblée générale de la société {company}"},
        "board": {"ag": "Le conseil d’administration", "gmbh": "La gérance",
                  "cooperative": "L’administration"},
        "scope": "En notre qualité d’organe de révision, nous avons contrôlé les comptes annuels "
                 "(bilan, compte de résultat et annexe) de la société {company} pour l’exercice arrêté au "
                 "{year_end}.",
        "responsibility": "{board} est responsable de l’établissement des comptes annuels, "
                          "alors que notre mission consiste à contrôler ces comptes.",
        "independence": "Nous attestons que nous remplissons les exigences légales d’agrément et "
                        "d’indépendance (art. 729 CO).",
        "services": {"bookkeeping": "Nous avons collaboré à la tenue de la comptabilité.",
                     "other": "Nous avons fourni d’autres prestations à la société.",
                     "both": "Nous avons collaboré à la tenue de la comptabilité et fourni "
                             "d’autres prestations à la société.",
                     "measures": "Des mesures appropriées sur le plan de l’organisation et du "
                                 "personnel garantissent un contrôle sûr."},
        "nature": "Notre contrôle a été effectué de manière restreinte (art. 729a CO). Il se "
                  "limite à des auditions, à des opérations de contrôle analytiques et à des "
                  "vérifications détaillées appropriées des documents disponibles dans "
                  "l’entreprise contrôlée. Le contrôle des processus et du système de contrôle "
                  "interne ainsi que les opérations destinées à déceler des fraudes ou d’autres "
                  "violations de la loi n’en font pas partie.",
        "subject_matter": {True: "les comptes annuels ainsi que la proposition relative à "
                                 "l’emploi du bénéfice",
                           False: "les comptes annuels"},
        "found": "Lors de notre contrôle, nous avons constaté ce qui suit :",
        "unmodified": "Lors de notre contrôle, nous n’avons pas rencontré d’élément nous "
                      "permettant de conclure que {matter} ne sont pas conformes à la loi et "
                      "aux statuts.",
        "qualified": "À l’exception des points ci-dessus, nous n’avons pas rencontré d’élément "
                     "nous permettant de conclure que {matter} ne sont pas conformes à la loi "
                     "et aux statuts.",
        "adverse": "En raison de l’importance des points ci-dessus, {matter} ne sont pas "
                   "conformes à la loi et aux statuts.",
        "over_indebted": "Nous attirons votre attention sur le fait que la société est "
                         "surendettée au sens de l’art. 725b CO.",
        "qualification": {"expert": "expert-réviseur agréé", "auditor": "réviseur agréé"},
        "lead": "réviseur responsable",
        "enclosures": ["Comptes annuels"],
        "proposal": "Proposition relative à l’emploi du bénéfice",
    },
    "de": {
        "subject": "Bericht der Revisionsstelle zur eingeschränkten Revision",
        "meeting": {"ag": "An die Generalversammlung der {company}",
                    "gmbh": "An die Gesellschafterversammlung der {company}",
                    "cooperative": "An die Generalversammlung der {company}"},
        "board": {"ag": "der Verwaltungsrat", "gmbh": "die Geschäftsführung",
                  "cooperative": "die Verwaltung"},
        "scope": "Als Revisionsstelle haben wir die Jahresrechnung (Bilanz, Erfolgsrechnung und "
                 "Anhang) der {company} für das am {year_end} abgeschlossene Geschäftsjahr "
                 "geprüft.",
        "responsibility": "Für die Jahresrechnung ist {board} verantwortlich, während unsere "
                          "Aufgabe darin besteht, diese zu prüfen.",
        "independence": "Wir bestätigen, dass wir die gesetzlichen Anforderungen hinsichtlich "
                        "Zulassung und Unabhängigkeit erfüllen (Art. 729 OR).",
        "services": {"bookkeeping": "Wir haben bei der Buchführung mitgewirkt.",
                     "other": "Wir haben andere Dienstleistungen für die Gesellschaft erbracht.",
                     "both": "Wir haben bei der Buchführung mitgewirkt und andere "
                             "Dienstleistungen für die Gesellschaft erbracht.",
                     "measures": "Geeignete organisatorische und personelle Massnahmen stellen "
                                 "eine verlässliche Prüfung sicher."},
        "nature": "Unsere Revision erfolgte als eingeschränkte Revision (Art. 729a OR). Sie "
                  "beschränkt sich auf Befragungen, analytische Prüfungshandlungen und "
                  "angemessene Detailprüfungen der beim geprüften Unternehmen vorhandenen "
                  "Unterlagen. Prüfungen der betrieblichen Abläufe und des internen "
                  "Kontrollsystems sowie Prüfungshandlungen zur Aufdeckung deliktischer "
                  "Handlungen oder anderer Gesetzesverstösse sind nicht Bestandteil dieser "
                  "Revision.",
        "subject_matter": {True: "die Jahresrechnung sowie der Antrag über die Verwendung des "
                                 "Bilanzgewinnes",
                           False: "die Jahresrechnung"},
        "found": "Bei unserer Revision haben wir Folgendes festgestellt:",
        "unmodified": "Bei unserer Revision sind wir nicht auf Sachverhalte gestossen, aus "
                      "denen wir schliessen müssten, dass {matter} nicht Gesetz und Statuten "
                      "{comply}.",
        "qualified": "Mit Ausnahme der oben erwähnten Punkte sind wir nicht auf Sachverhalte "
                     "gestossen, aus denen wir schliessen müssten, dass {matter} nicht Gesetz "
                     "und Statuten {comply}.",
        "adverse": "Aufgrund der Bedeutung der oben erwähnten Punkte {comply} {matter} nicht "
                   "Gesetz und Statuten.",
        "verbs": {True: {"comply": "entsprechen"}, False: {"comply": "entspricht"}},
        "over_indebted": "Wir machen darauf aufmerksam, dass die Gesellschaft im Sinne von "
                         "Art. 725b OR überschuldet ist.",
        "qualification": {"expert": "zugelassener Revisionsexperte",
                          "auditor": "zugelassener Revisor"},
        "lead": "leitender Revisor",
        "enclosures": ["Jahresrechnung"],
        "proposal": "Antrag über die Verwendung des Bilanzgewinnes",
    },
    "it": {
        "subject": "Relazione dell’ufficio di revisione sulla revisione limitata",
        "meeting": {"ag": "All’assemblea generale della {company}",
                    "gmbh": "All’assemblea dei soci della {company}",
                    "cooperative": "All’assemblea generale della {company}"},
        "board": {"ag": "il consiglio d’amministrazione", "gmbh": "la gerenza",
                  "cooperative": "l’amministrazione"},
        "scope": "In qualità di ufficio di revisione abbiamo verificato il conto annuale "
                 "(bilancio, conto economico e allegato) della {company} per l’esercizio chiuso "
                 "al {year_end}.",
        "responsibility": "Del conto annuale è responsabile {board}, mentre il nostro compito "
                          "consiste nella sua verifica.",
        "independence": "Confermiamo di adempiere i requisiti legali relativi all’abilitazione e "
                        "all’indipendenza (art. 729 CO).",
        "services": {"bookkeeping": "Abbiamo partecipato all’attività contabile.",
                     "other": "Abbiamo fornito altri servizi alla società.",
                     "both": "Abbiamo partecipato all’attività contabile e fornito altri "
                             "servizi alla società.",
                     "measures": "Misure adeguate a livello organizzativo e di personale "
                                 "garantiscono una verifica affidabile."},
        "nature": "La nostra verifica è stata effettuata come revisione limitata (art. 729a CO). "
                  "Essa si limita a interrogazioni, verifiche analitiche e adeguate verifiche di "
                  "dettaglio della documentazione disponibile presso la società verificata. Le "
                  "verifiche dei processi aziendali e del sistema di controllo interno, nonché "
                  "le procedure volte a individuare atti illeciti o altre violazioni della legge, "
                  "non sono oggetto di questa revisione.",
        "subject_matter": {True: "il conto annuale e la proposta d’impiego dell’utile di "
                                 "bilancio",
                           False: "il conto annuale"},
        "found": "Nel corso della nostra revisione abbiamo constatato quanto segue:",
        "unmodified": "Nel corso della nostra revisione non abbiamo riscontrato fatti dai quali "
                      "si debba dedurre che {matter} non {comply} alla legge e allo "
                      "statuto.",
        "qualified": "Ad eccezione dei punti sopra indicati, non abbiamo riscontrato fatti dai "
                     "quali si debba dedurre che {matter} non {comply} alla legge e allo "
                     "statuto.",
        "adverse": "A causa dell’importanza dei punti sopra indicati, {matter} non {is_compliant} "
                   "alla legge e allo statuto.",
        "verbs": {True: {"comply": "siano conformi", "is_compliant": "sono conformi"},
                  False: {"comply": "sia conforme", "is_compliant": "è conforme"}},
        "over_indebted": "Richiamiamo l’attenzione sul fatto che la società presenta "
                         "un’eccedenza di debiti ai sensi dell’art. 725b CO.",
        "qualification": {"expert": "perito revisore abilitato", "auditor": "revisore abilitato"},
        "lead": "revisore responsabile",
        "enclosures": ["Conto annuale"],
        "proposal": "Proposta d’impiego dell’utile di bilancio",
    },
    "en": {
        "subject": "Report of the statutory auditor on the limited audit",
        "meeting": {"ag": "To the general meeting of {company}",
                    "gmbh": "To the members’ meeting of {company}",
                    "cooperative": "To the general meeting of {company}"},
        "board": {"ag": "the board of directors", "gmbh": "the management",
                  "cooperative": "the board"},
        "scope": "As statutory auditor, we have examined the annual accounts (balance sheet, "
                 "income statement and notes) of {company} for the financial year ended "
                 "{year_end}.",
        "responsibility": "These annual accounts are the responsibility of {board}; our "
                          "responsibility is to examine them.",
        "independence": "We confirm that we meet the legal requirements on licensing and "
                        "independence (Art. 729 CO).",
        "services": {"bookkeeping": "We took part in keeping the accounts.",
                     "other": "We provided other services to the company.",
                     "both": "We took part in keeping the accounts and provided other services "
                             "to the company.",
                     "measures": "Appropriate organisational and staffing measures ensure a "
                                 "reliable audit."},
        "nature": "Our audit was a limited audit (Art. 729a CO). It is limited to inquiries, "
                  "analytical procedures and appropriate detailed tests of the documents "
                  "available at the audited company. Tests of processes and of the internal "
                  "control system, and procedures to detect fraud or other breaches of the law, "
                  "are not part of this audit.",
        "subject_matter": {True: "the annual accounts and the proposed appropriation of the "
                                 "available earnings",
                           False: "the annual accounts"},
        "found": "In our audit, we found the following:",
        "unmodified": "Based on our audit, nothing has come to our attention that causes us to "
                      "believe that {matter} do not comply with Swiss law and the articles.",
        "qualified": "Except for the matters above, nothing has come to our attention that "
                     "causes us to believe that {matter} do not comply with Swiss law and the "
                     "articles.",
        "adverse": "Because of the significance of the matters above, {matter} do not comply "
                   "with Swiss law and the articles.",
        "over_indebted": "We draw attention to the fact that the company is over-indebted "
                         "within the meaning of Art. 725b CO.",
        "qualification": {"expert": "licensed audit expert", "auditor": "licensed auditor"},
        "lead": "auditor in charge",
        "enclosures": ["Annual accounts"],
        "proposal": "Proposed appropriation of available earnings",
    },
}  # fmt: skip


class LimitedAuditInput(BaseModel):
    language: Language = "fr"
    auditor: Party = Field(description="The audit firm")
    company: str = Field(min_length=1, max_length=80, description="Name of the audited company")
    company_address: list[str] = Field(default_factory=list, max_length=5)
    legal_form: Literal["ag", "gmbh", "cooperative"] = "ag"
    place: str = Field(min_length=1, max_length=80)
    date: dt.date
    year_end: dt.date
    opinion: Literal["unmodified", "qualified", "adverse"] = "unmodified"
    findings: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(
        default_factory=list, max_length=6,
        description="The auditor's findings, written by the auditor (needed unless unmodified)",
    )  # fmt: skip
    profit_proposal: bool = Field(
        default=True, description="The board proposes an appropriation of available earnings"
    )
    bookkeeping: bool = Field(default=False, description="The auditor helped keep the accounts")
    other_services: bool = False
    over_indebted: bool = False
    lead_auditor: str = Field(min_length=1, max_length=120)
    qualification: Literal["expert", "auditor"] = Field(
        default="auditor", description="Licensed audit expert or licensed auditor (RAB)"
    )
    co_signatory: str | None = Field(default=None, max_length=150)


def limited_audit_report(p: LimitedAuditInput) -> Output:
    t, c = LIMITED[p.language], COMMON[p.language]
    if p.year_end >= p.date:
        raise ValueError("the report is dated after the year end")
    if p.opinion != "unmodified" and not p.findings:
        raise ValueError("a qualified or adverse opinion needs the findings")
    if p.opinion == "unmodified" and p.findings:
        raise ValueError("findings change the opinion: choose qualified or adverse")
    year_end = long_date(p.year_end, p.language)
    matter = t["subject_matter"][p.profit_proposal]
    verbs = t.get("verbs", {}).get(p.profit_proposal, {})
    paragraphs = [
        t["scope"].format(company=p.company, year_end=year_end),
        t["responsibility"].format(board=t["board"][p.legal_form]),
    ]
    independence = [t["independence"]]
    services = t["services"]
    if p.bookkeeping or p.other_services:
        key = "both" if p.bookkeeping and p.other_services else (
            "bookkeeping" if p.bookkeeping else "other")  # fmt: skip
        independence += [services[key], services["measures"]]
    paragraphs += [" ".join(independence), t["nature"]]
    if p.opinion == "unmodified":
        paragraphs.append(t["unmodified"].format(matter=matter, **verbs))
    else:
        paragraphs.append(t["found"])
        paragraphs += [f"– {f.strip()}" for f in p.findings]
        paragraphs.append(t[p.opinion].format(matter=matter, **verbs))
    if p.over_indebted:
        paragraphs.append(t["over_indebted"])
    lead = f"{p.lead_auditor}, {t['qualification'][p.qualification]}, {t['lead']}"
    notes = [
        "Draft only: the auditor in charge reviews and signs it (art. 729b al. 2 CO). Align the "
        "wording with the limited-audit standard template your firm uses.",
        "The opinion is the auditor's judgement; this template only words the opinion chosen.",
    ]
    if p.bookkeeping or p.other_services:
        notes.append("Where the auditor checks its own work, document the organisational and "
                     "staffing measures (art. 729 al. 2 CO).")  # fmt: skip
    if p.over_indebted:
        notes.append("If the company is manifestly over-indebted and the board does not notify "
                     "the court, the auditor does (art. 729c CO).")  # fmt: skip
    if p.opinion == "adverse":
        notes.append("Check whether the general meeting may still approve the annual accounts "
                     "and what the articles require.")  # fmt: skip
    meeting = t["meeting"][p.legal_form].format(company=p.company)
    letter = Letter(
        language=p.language,
        sender=p.auditor,
        recipient=Party(name=meeting, address=p.company_address),
        place=p.place,
        date=p.date,
        subject=t["subject"],
        salutation="",
        paragraphs=paragraphs,
        closing=p.auditor.name,
        signatories=[lead, p.co_signatory] if p.co_signatory else [lead],
        enclosures=t["enclosures"] + ([t["proposal"]] if p.profit_proposal else []),
        enclosures_label=c["enclosures"],
    )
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
        Template(name="balance-confirmation", title="Balance confirmation for the auditor",
                 input_model=ConfirmationInput, build=balance_confirmation),
        Template(name="limited-audit-report", title="Limited audit report (draft)",
                 input_model=LimitedAuditInput, build=limited_audit_report),
    )
}  # fmt: skip


def build(name: str, values: dict[str, Any]) -> Output:
    """Validate the inputs of a template and build its letter (KeyError if unknown)."""
    template = TEMPLATES[name]
    return template.build(template.input_model.model_validate(values))
