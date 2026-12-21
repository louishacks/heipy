"""Build the fictitious client file of the pre-review page (`web/static/demo/*.zip`).

A joinery company, one year of books: trial balance and journal (Excel, one row per entry
with a debit and a credit account), one camt.053 statement, four VAT returns and the AHV
wage statement (PDF), and a lease that no check uses. Everything is invented; the PDFs
carry a "fictitious document" line and copy no official form. The books are consistent
except for the errors listed in `ERRORS`, which the pre-review must find
(`tests/test_demo_dossier.py`).

    uv run python scripts/make_demo_dossier.py
"""

from __future__ import annotations

import datetime as dt
import io
import random
import zipfile
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Font

OUT = Path(__file__).resolve().parents[1] / "src/heipy/web/static/demo/menuiserie-exemple-sa.zip"
CLIENT = "Menuiserie Exemple SA"
FICTIVE = "Document fictif, créé pour la démonstration de Heipy"
IBAN = "CH9300762011623852957"  # the usual sample IBAN
YEAR = 2025

# What is wrong in the file, on purpose (amounts in CHF).
ERRORS = {
    "payment_booked_next_year": 6486.00,  # on the statement 30.12, booked 05.01 of the next year
    "private_card_payment": -2340.00,  # on the statement in July, never booked
    "invoice_not_declared": 18600.00,  # invoice of 29.12, missing in the Q4 VAT return
    "bonus_not_declared": 15000.00,  # booked in 5000, missing in the AHV statement
    "invoice_booked_twice": 4380.00,  # two vouchers, same supplier invoice
    "cash_negative": -312.40,
}

LABELS = {
    1000: "Caisse",
    1020: "Banque, compte courant",
    1100: "Créances clients",
    1109: "Ducroire",
    1170: "Impôt préalable TVA",
    1200: "Stock de bois et fournitures",
    1500: "Machines d'atelier",
    1509: "Amortissements cumulés machines",
    1530: "Véhicules",
    1539: "Amortissements cumulés véhicules",
    2000: "Dettes fournisseurs",
    2200: "TVA due",
    2270: "Assurances sociales à payer",
    2300: "Passifs de régularisation",
    2450: "Emprunt bancaire",
    2800: "Capital-actions",
    2950: "Réserve légale issue du bénéfice",
    2970: "Bénéfice reporté",
    3000: "Ventes de mobilier et agencements",
    3400: "Prestations de pose",
    4000: "Achats de bois et panneaux",
    4400: "Sous-traitance",
    5000: "Salaires",
    5700: "Charges sociales",
    6000: "Loyer de l'atelier",
    6200: "Frais de véhicules",
    6300: "Assurances",
    6500: "Frais d'administration",
    6600: "Publicité",
    6800: "Amortissements",
    6900: "Charges financières",
    8900: "Impôts directs",
}
# Centimes, debit positive, on 1 January (2970 balances).
OPENING = {
    1000: 124000, 1020: 14832055, 1100: 9248030, 1109: -460000, 1170: 0, 1200: 6800000,
    1500: 18400000, 1509: -9600000, 1530: 6200000, 1539: -3800000, 2000: -5864025,
    2200: -2327140, 2270: -1230000, 2300: -900000, 2450: -12000000, 2800: -10000000,
    2950: -2000000,
}  # fmt: skip
PRIOR_PROFIT = 6_140_000
CLIENTS = [
    "Bureau Alpha Sàrl", "Régie du Vallon SA", "Hôtel Belle-Rive", "Commune de Montfleuri",
    "Cabinet Dr Exemple", "Boulangerie Dupain", "École Les Tilleuls", "Architectes Trait Net",
    "PPE Les Cerisiers", "Garage du Pont", "Pharmacie du Lac", "Famille Modèle",
]  # fmt: skip
MATERIALS = ["Bois Démo SA", "Panneaux Fictifs SA", "Quincaillerie Modèle"]
SUBS = ["Vitrerie Exemple", "Laque & Finition Démo"]
STAFF = [
    ("Exemple Anne", 7400), ("Modèle Bruno", 6350), ("Démo Carla", 6100), ("Test David", 5900),
    ("Fictif Elena", 5450), ("Essai Fabien", 3400),
]  # fmt: skip


class Books:
    def __init__(self) -> None:
        self.rows: list[tuple[dt.date, int, list[tuple[int, int, int]], str]] = []
        self.bank: list[tuple[dt.date, int, str]] = []  # statement lines
        self.order = 0

    def book(self, day: dt.date, text: str, *lines: tuple[int, int, int]) -> None:
        """One voucher: (debit account, credit account, centimes) lines."""
        self.order += 1
        self.rows.append((day, self.order, list(lines), text))

    def pay(self, day: dt.date, account: int, amount: int, text: str, lag: int = 0) -> None:
        """Booked against the bank and on the statement: amount > 0 comes in."""
        line = (1020, account, amount) if amount > 0 else (account, 1020, -amount)
        self.book(day, text, line)
        self.bank.append((min(day + dt.timedelta(days=lag), dt.date(YEAR, 12, 31)), amount, text))


def workday(day: dt.date) -> dt.date:
    while day.weekday() > 4:
        day += dt.timedelta(days=1)
    return day


def vat(net: int) -> int:
    return round(net * 81 / 1000)


def build() -> tuple[Books, dict[int, int], int]:
    """The books, the turnover declared per quarter and the AHV wages declared (centimes)."""
    rnd = random.Random(7781)  # noqa: S311
    b = Books()
    end = dt.date(YEAR, 12, 31)
    sales: dict[int, int] = defaultdict(int)
    input_vat: dict[int, int] = defaultdict(int)
    number = 0
    unpaid = ""

    b.pay(
        dt.date(YEAR, 1, 20), 1100, 5212030, f"Encaissements clients {YEAR - 1}, Régie du Vallon SA"
    )
    b.pay(dt.date(YEAR, 1, 27), 1100, 4036000, f"Encaissement client {YEAR - 1}, Hôtel Belle-Rive")
    b.pay(dt.date(YEAR, 1, 15), 2000, -5864025, f"Paiement fournisseurs {YEAR - 1}")
    b.pay(dt.date(YEAR, 1, 12), 2270, -1230000, f"Caisse de compensation, solde {YEAR - 1}")
    b.pay(dt.date(YEAR, 2, 25), 2200, -2327140, f"AFC, TVA 4e trimestre {YEAR - 1}")
    b.book(dt.date(YEAR, 1, 3), f"Extourne passifs transitoires {YEAR - 1}", (2300, 6500, 900000))
    b.book(
        dt.date(YEAR, 6, 12), f"Affectation du bénéfice {YEAR - 1} selon AG", (2970, 2950, 292000)
    )

    def purchase(day: dt.date, account: int, supplier: str, net: int, ref: int, times: int = 1,
                 days: int = 30) -> None:  # fmt: skip
        text = f"Facture {ref} {supplier}"
        for _ in range(times):
            b.book(day, text, (account, 2000, net), (1170, 2000, vat(net)))
            input_vat[(day.month - 1) // 3] += vat(net)
        due = workday(day + dt.timedelta(days=days))
        if due <= end:
            b.pay(due, 2000, -(net + vat(net)), f"Paiement {text.lower()}", rnd.choice((0, 0, 1)))

    for month in range(1, 13):
        first = dt.date(YEAR, month, 1)
        quarter = (month - 1) // 3
        offsets = sorted(rnd.randrange(0, 25) for _ in range(8 if month not in (7, 8) else 5))
        for offset in offsets:
            number += 1
            day = workday(first + dt.timedelta(days=offset))
            net = rnd.randrange(460000, 2560000, 500)
            account = 3000 if rnd.random() < 0.78 else 3400
            who = rnd.choice(CLIENTS)
            text = f"Facture {YEAR}-{number:03d} {who}"
            b.book(day, text, (1100, account, net), (1100, 2200, vat(net)))
            sales[quarter] += net
            due = workday(day + dt.timedelta(days=rnd.randrange(18, 48)))
            if due <= dt.date(YEAR, 12, 23):
                lag = 0 if number != 40 else 5
                b.pay(due, 1100, net + vat(net), f"Paiement {text[8:]}", lag)
        if month == 11:  # paid on 30.12, booked in January: see ERRORS
            number += 1
            unpaid = f"{YEAR}-{number:03d} Bureau Alpha Sàrl"
            b.book(dt.date(YEAR, 11, 27), f"Facture {unpaid}",
                   (1100, 3400, 600000), (1100, 2200, vat(600000)))  # fmt: skip
            sales[quarter] += 600000
        for _ in range(4):
            day = workday(first + dt.timedelta(days=rnd.randrange(0, 26)))
            purchase(day, 4000, rnd.choice(MATERIALS), rnd.randrange(520000, 1580000, 5),
                     rnd.randrange(3000, 9999))  # fmt: skip
        day = workday(first + dt.timedelta(days=rnd.randrange(3, 24)))
        purchase(day, 4400, rnd.choice(SUBS), rnd.randrange(280000, 760000, 5),
                 rnd.randrange(300, 999))  # fmt: skip
        purchase(workday(first + dt.timedelta(days=8)), 6200, "Station Démo",
                 rnd.randrange(62000, 118000, 5), 100 + month, days=15)  # fmt: skip
        purchase(workday(first + dt.timedelta(days=11)), 6500, "Télécom et bureau Exemple",
                 rnd.randrange(118000, 176000, 5), 500 + month, days=12)  # fmt: skip
        if month in (3, 6, 10):
            purchase(workday(first + dt.timedelta(days=5)), 6600, "Agence Modèle", 410000, month)

        b.pay(workday(first), 6000, -680000, f"Loyer atelier {month:02d}.{YEAR}")
        gross = sum(w for _, w in STAFF) * 100 * (2 if month == 12 else 1)
        cut = round(gross * 0.1335)
        pay_day = dt.date(YEAR, month, 25 if month != 12 else 22)
        while pay_day.weekday() > 4:
            pay_day -= dt.timedelta(days=1)
        label = f"Salaires {month:02d}.{YEAR}" + (" et 13e" if month == 12 else "")
        b.book(pay_day, f"Retenues sociales {month:02d}.{YEAR}", (5000, 2270, cut))
        b.pay(pay_day, 5000, -(gross - cut), label)
        employer = round(gross * 0.158)
        b.book(pay_day, f"Charges sociales employeur {month:02d}.{YEAR}", (5700, 2270, employer))
        if month < 12:
            day = workday(dt.date(YEAR, month + 1, 10))
            b.pay(day, 2270, -(cut + employer), f"Caisse de compensation {month:02d}.{YEAR}")
        if month % 3 == 0:
            day = workday(dt.date(YEAR, month, 28)) if month != 12 else dt.date(YEAR, 12, 23)
            b.pay(day, 2450, -500000, "Amortissement emprunt bancaire")
            b.pay(day, 6900, -(78000 - month * 1200), "Intérêts emprunt bancaire")
            b.pay(dt.date(YEAR, month, 20), 8900, -390000, f"Acompte impôts {month:02d}.{YEAR}")

    b.pay(dt.date(YEAR, 1, 29), 6300, -842000, f"Primes d'assurance {YEAR}")

    # The errors.
    late = round(ERRORS["invoice_not_declared"] * 100)
    b.book(dt.date(YEAR, 12, 29), f"Facture {YEAR}-{number + 1:03d} Hôtel Belle-Rive",
           (1100, 3000, late), (1100, 2200, vat(late)))  # fmt: skip
    bonus = round(ERRORS["bonus_not_declared"] * 100)
    b.pay(dt.date(YEAR, 12, 18), 5000, -bonus, "Gratification direction")
    twice = round(ERRORS["invoice_booked_twice"] * 100)
    purchase(dt.date(YEAR, 11, 12), 4000, "Panneaux Fictifs SA", twice, 7781, times=2)
    private = round(ERRORS["private_card_payment"] * 100)
    b.bank.append((dt.date(YEAR, 7, 17), private, "Carte 4471, Agence de voyages Soleil"))
    received = round(ERRORS["payment_booked_next_year"] * 100)
    text = f"Paiement {unpaid}"
    b.bank.append((dt.date(YEAR, 12, 30), received, text))
    b.book(dt.date(YEAR + 1, 1, 5), text, (1020, 1100, received))
    b.pay(dt.date(YEAR, 3, 6), 1000, -100000, "Retrait caisse")
    b.pay(dt.date(YEAR, 9, 4), 1000, -100000, "Retrait caisse")
    spent = OPENING[1000] + 200000 - round(ERRORS["cash_negative"] * 100)
    small = [rnd.randrange(4500, 21000, 5) for _ in range(23)]
    scale = spent / sum(small)
    small = [round(x * scale / 5) * 5 for x in small]
    small[-1] += spent - sum(small)
    for i, x in enumerate(small):
        day = workday(dt.date(YEAR, 1, 8) + dt.timedelta(days=15 * i))
        b.book(day, rnd.choice(("Petit matériel", "Parking et péages", "Repas de chantier")),
               (6500, 1000, x))  # fmt: skip

    for quarter in range(4):
        close = dt.date(YEAR, quarter * 3 + 3, 31 if quarter in (0, 3) else 30)
        b.book(close, f"Impôt préalable trimestre {quarter + 1}", (2200, 1170, input_vat[quarter]))
        if quarter < 3:
            due = workday(dt.date(YEAR, quarter * 3 + 5, 26))
            b.pay(due, 2200, -(vat(sales[quarter]) - input_vat[quarter]),
                  f"AFC, TVA trimestre {quarter + 1}")  # fmt: skip
    b.book(end, "Amortissement machines", (6800, 1509, 1840000))
    b.book(end, "Amortissement véhicules", (6800, 1539, 960000))
    b.book(end, "Honoraires de bouclement à recevoir", (6500, 2300, 850000))
    wages = sum(w for _, w in STAFF) * 100 * 13
    return b, dict(sales), wages


def numbered(b: Books) -> list[tuple[int, dt.date, int, int, int, str]]:
    """Journal rows in date order; voucher numbers run without a gap."""
    out = []
    for voucher, (day, _, lines, text) in enumerate(sorted(b.rows, key=lambda r: r[:2]), 1001):
        out += [(voucher, day, debit, credit, x, text) for debit, credit, x in lines]
    return out


def balances(b: Books) -> dict[int, int]:
    total = defaultdict(int, OPENING)
    total[2970] = -sum(OPENING.values())
    for day, _, lines, _ in b.rows:
        if day.year == YEAR:
            for debit, credit, x in lines:
                total[debit] += x
                total[credit] -= x
    return total


def prior(now: dict[int, int]) -> dict[int, int]:
    """The prior year: the opening balance sheet before the profit is carried forward, and an income
    statement close to this year except for subcontracting."""
    rnd = random.Random(7)  # noqa: S311
    past = dict(OPENING)
    past[2970] = -sum(OPENING.values()) + PRIOR_PROFIT
    for a in (x for x in LABELS if x >= 3000):
        factor = 0.58 if a == 4400 else rnd.uniform(0.93, 1.02)
        past[a] = round(now[a] * factor / 1000) * 1000
    past[4000] += -PRIOR_PROFIT - sum(v for a, v in past.items() if a >= 3000)
    return past


def workbook(title: list[str], header: list[str], rows: list[list[object]], widths: list[int],
             money: set[int]) -> bytes:  # fmt: skip
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    for x in title:
        ws.append([x])
        ws.cell(ws.max_row, 1).font = Font(bold=True, size=13)
    ws.append([])
    ws.append(header)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append(r)
        for i, c in enumerate(ws[ws.max_row]):
            if i in money:
                c.number_format = "#,##0.00"
            elif isinstance(c.value, dt.date):
                c.number_format = "DD.MM.YYYY"
    for i, w in enumerate(widths):
        ws.column_dimensions["ABCDEFGH"[i]].width = w
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def camt(b: Books) -> str:
    opening = OPENING[1020]
    closing = opening + sum(x for _, x, _ in b.bank)

    def balance(code: str, value: int, day: str) -> str:
        return (f"      <Bal>\n        <Tp><CdOrPrtry><Cd>{code}</Cd></CdOrPrtry></Tp>\n"
                f'        <Amt Ccy="CHF">{abs(value) / 100:.2f}</Amt>'
                f"<CdtDbtInd>{'CRDT' if value >= 0 else 'DBIT'}</CdtDbtInd>"
                f"<Dt><Dt>{day}</Dt></Dt>\n      </Bal>\n")  # fmt: skip

    entries = ""
    for n, (day, x, text) in enumerate(sorted(b.bank, key=lambda r: r[0]), 1):
        amount = f'<Amt Ccy="CHF">{abs(x) / 100:.2f}</Amt>'
        entries += (
            f"      <Ntry>\n        {amount}<CdtDbtInd>{'CRDT' if x > 0 else 'DBIT'}</CdtDbtInd>"
            f"<Sts><Cd>BOOK</Cd></Sts>\n        <BookgDt><Dt>{day}</Dt></BookgDt>"
            f"<AcctSvcrRef>D{n:04d}</AcctSvcrRef>\n        <NtryDtls><TxDtls>{amount}"
            f"<RmtInf><Ustrd>{escape(text)}</Ustrd></RmtInf></TxDtls></NtryDtls>\n      </Ntry>\n"
        )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- {FICTIVE} -->
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08">
  <BkToCstmrStmt>
    <GrpHdr><MsgId>DEMO-{YEAR}</MsgId><CreDtTm>{YEAR + 1}-01-01T06:00:00</CreDtTm></GrpHdr>
    <Stmt>
      <Id>DEMO-STMT-{YEAR}</Id>
      <FrToDt><FrDtTm>{YEAR}-01-01T00:00:00</FrDtTm><ToDtTm>{YEAR}-12-31T23:59:59</ToDtTm></FrToDt>
      <Acct><Id><IBAN>{IBAN}</IBAN></Id><Ccy>CHF</Ccy></Acct>
{balance("OPBD", opening, f"{YEAR}-01-01")}{balance("CLBD", closing, f"{YEAR}-12-31")}{entries}    </Stmt>
  </BkToCstmrStmt>
</Document>
"""


def chf(x: int) -> str:
    return f"{x / 100:,.2f}".replace(",", "'")


def pdf(title: str, intro: list[str], rows: list[tuple[str, str, str]], bold: set[int]) -> bytes:
    p = FPDF(format="A4", unit="mm")
    p.set_creation_date(dt.datetime(YEAR + 1, 1, 10, tzinfo=dt.UTC))
    p.set_margins(20, 20, 20)
    p.add_page()
    p.set_font("Helvetica", "I", 8)
    p.cell(0, 5, FICTIVE, new_x="LMARGIN", new_y="NEXT")
    p.set_font("Helvetica", "B", 16)
    p.cell(0, 14, title, new_x="LMARGIN", new_y="NEXT")
    p.set_font("Helvetica", "", 10)
    for x in intro:
        p.multi_cell(0, 6, x, new_x="LMARGIN", new_y="NEXT")
    p.ln(4)
    for i, (code, label, value) in enumerate(rows):
        p.set_font("Helvetica", "B" if i in bold else "", 10)
        p.cell(18, 8, code, border="B")
        p.cell(112, 8, label, border="B")
        p.cell(40, 8, value, border="B", align="R", new_x="LMARGIN", new_y="NEXT")
    return bytes(p.output())


def files() -> dict[str, bytes]:
    b, sales, wages = build()
    now = balances(b)
    past = prior(now)
    assert sum(now.values()) == 0 and sum(past.values()) == 0
    tb: list[list[object]] = [
        [a, label, now[a] / 100, past.get(a, 0) / 100] for a, label in LABELS.items()
    ]
    journal: list[list[object]] = [
        [v, d, debit, credit, x / 100, text] for v, d, debit, credit, x, text in numbered(b)
    ]
    out = {
        f"01 Comptabilité/Balance au 31.12.{YEAR}.xlsx": workbook(
            [f"{CLIENT} (société fictive)", f"Balance au 31.12.{YEAR}, en CHF"],
            ["Compte", "Libellé", f"Solde 31.12.{YEAR}", f"Solde 31.12.{YEAR - 1}"],
            tb, [10, 38, 18, 18], {2, 3},
        ),
        f"01 Comptabilité/Journal {YEAR}.xlsx": workbook(
            [f"{CLIENT} (société fictive)", f"Journal {YEAR}"],
            ["Pièce", "Date", "Compte débit", "Compte crédit", "Montant", "Libellé"],
            journal, [8, 12, 13, 13, 14, 52], {4},
        ),
        f"02 Banque/Relevé camt.053 {YEAR}.xml": camt(b).encode(),
    }  # fmt: skip
    for q in range(4):
        start = dt.date(YEAR, q * 3 + 1, 1)
        end = dt.date(YEAR, q * 3 + 3, 31 if q in (0, 3) else 30)
        due = vat(sales[q])
        out[f"03 TVA/Décompte TVA T{q + 1} {YEAR}.pdf"] = pdf(
            f"Décompte TVA, trimestre {q + 1}",
            [CLIENT, "Méthode effective, contre-prestations convenues",
             f"Période : {start:%d.%m.%Y} - {end:%d.%m.%Y}"],
            [("200", "Total des contre-prestations", chf(sales[q])),
             ("299", "Chiffre d'affaires imposable", chf(sales[q])),
             ("303", "Taux normal 8.1 %, impôt", chf(due))],
            {0},
        )  # fmt: skip
    staff = [("", name, chf(w * 1300)) for name, w in STAFF]
    out[f"04 Salaires/Attestation salaires AVS {YEAR}.pdf"] = pdf(
        f"Attestation des salaires {YEAR}",
        [CLIENT, "Déclaration annuelle à la caisse de compensation"],
        [*staff, ("", "Total des salaires AVS", chf(wages))],
        {len(staff)},
    )
    out["05 Divers/Contrat de bail atelier.pdf"] = pdf(
        "Contrat de bail", [CLIENT, "Atelier, zone artisanale de Montfleuri"],
        [("", "Loyer mensuel", chf(680000))], set(),
    )  # fmt: skip
    return out


if __name__ == "__main__":
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files().items():
            info = zipfile.ZipInfo(f"{CLIENT}/{name}", (YEAR + 1, 1, 10, 8, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    print(OUT, OUT.stat().st_size)
