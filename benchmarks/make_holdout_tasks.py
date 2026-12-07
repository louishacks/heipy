"""Build benchmarks/tasks-holdout.jsonl: 32 new questions, written on 2026-12-07 before the
primitives they will measure (copied identifiers, guided repair, category lexicons,
format instructions) and frozen in their own commit before that code.

They cover the skills that work without live data (finance, VAT, payroll, QR-bill,
statistics, calculator) plus questions that should be declined. Expected values never
come from Peritus code: closed-form formulas, plain arithmetic on the official rules (the
same legal values as benchmarks/make_accounting_tasks.py) and a separate implementation of
the check digits.

Run: python benchmarks/make_holdout_tasks.py   (rewrites benchmarks/tasks-holdout.jsonl)
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS: list[dict] = []

# 2026 rules (LTVA art. 25, LAVS/LAI/LAPG, LACI art. 3, LPP art. 7, 8, 16)
VAT_NORMAL, VAT_REDUCED, VAT_HOTEL = 0.081, 0.026, 0.038
VAT_2023 = {"normal": 0.077, "reduced": 0.025, "accommodation": 0.037}
FIRST_PILLAR = 0.0435 + 0.007 + 0.0025
ALV, ALV_CAP = 0.011, 148_200
BVG_ENTRY, BVG_COORD, BVG_MAX, BVG_MIN = 22_680, 26_460, 90_720, 3_780
AGE_CREDITS = [(25, 34, 0.07), (35, 44, 0.10), (45, 54, 0.15), (55, 65, 0.18)]


def task(id, category, query, value, unit, *, skill, path, abs_tol=0.01, scale=1.0, truth=""):
    TASKS.append(
        {
            "id": id,
            "category": category,
            "query": query,
            "expected": {
                "value": None if value is None else round(value, 6),
                "unit": unit,
                "abs_tol": abs_tol,
                "rel_tol": None,
            },
            "peritus": {"skill": skill, "path": path, "scale": scale},
            "truth": truth,
        }
    )


def abstain(id, query, truth):
    TASKS.append(
        {
            "id": id,
            "category": "abstain",
            "query": query,
            "expected": {"value": None, "unit": None, "abs_tol": None, "rel_tol": None},
            "peritus": {"skill": None, "path": None, "scale": 1.0},
            "truth": truth,
        }
    )


def bvg_half(annual: float, age: int) -> float:
    if annual <= BVG_ENTRY:
        return 0.0
    coordinated = max(min(annual, BVG_MAX) - BVG_COORD, BVG_MIN)
    rate = next(r for lo, hi, r in AGE_CREDITS if lo <= age <= hi)
    return coordinated * rate / 2


def employee_deductions(annual: float, age: int) -> float:
    return annual * FIRST_PILLAR + min(annual, ALV_CAP) * ALV + bvg_half(annual, age)


def qrr_check_digit(digits: str) -> int:
    table = [0, 9, 4, 6, 8, 2, 7, 1, 3, 5]
    carry = 0
    for d in digits:
        carry = table[(carry + int(d)) % 10]
    return (10 - carry) % 10


def scor_check_digits(reference: str) -> int:
    number = int("".join(str(int(c, 36)) for c in reference + "RF00"))
    return 98 - number % 97


def annuity_fv(payment: float, r: float, n: int, begin: bool = False) -> float:
    fv = payment * ((1 + r) ** n - 1) / r
    return fv * (1 + r) if begin else fv


# --------------------------------------------------------------------------- finance

FIN = "financial-calculator"
task(
    "h-fin-01",
    "finance",
    "Je verse CHF 250 à la fin de chaque mois pendant 30 ans sur un compte rémunéré à 3 % par an, capitalisation mensuelle. Combien aurai-je à la fin ?",
    annuity_fv(250, 0.03 / 12, 360),
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="250 ((1+r)^360 - 1)/r, r = 0.03/12",
)
task(
    "h-fin-02",
    "finance",
    "How much do I need to set aside today at 2.5 % a year, compounded annually, to have CHF 40,000 in 8 years?",
    40000 / 1.025**8,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="40000 / 1.025^8",
)
task(
    "h-fin-03",
    "finance",
    "Ich habe heute CHF 15'000 und zahle zusätzlich am Ende jedes Jahres CHF 2'000 ein, 10 Jahre lang, zu 4 % Jahreszins. Wie hoch ist das Endkapital?",
    15000 * 1.04**10 + annuity_fv(2000, 0.04, 10),
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="15000 x 1.04^10 + 2000 ((1.04^10 - 1)/0.04)",
)
task(
    "h-fin-04",
    "finance",
    "Placement de CHF 8'000 à 1,8 % par an pendant 6 ans avec capitalisation trimestrielle : quel est le capital final ?",
    8000 * (1 + 0.018 / 4) ** 24,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="8000 (1 + 0.018/4)^24",
)
task(
    "h-fin-05",
    "finance",
    "Mein Lohn stieg in 5 Jahren von CHF 72'000 auf CHF 81'000. Wie hoch war das durchschnittliche jährliche Wachstum in Prozent?",
    ((81000 / 72000) ** (1 / 5) - 1) * 100,
    "percent",
    skill=FIN,
    path=["result"],
    scale=100,
    abs_tol=0.01,
    truth="(81000/72000)^(1/5) - 1",
)
task(
    "h-fin-06",
    "finance",
    "With annual inflation of 1.2 %, how much will a basket that costs CHF 250 today cost in 9 years?",
    250 * 1.012**9,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=0.05,
    truth="250 x 1.012^9",
)
task(
    "h-fin-07",
    "finance",
    "J'épargne CHF 100 au début de chaque mois pendant 18 ans pour mon enfant, à 2 % par an capitalisés mensuellement. Quel montant aura-t-il à 18 ans ?",
    annuity_fv(100, 0.02 / 12, 216, begin=True),
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="annuity due: 100 ((1+r)^216 - 1)/r x (1+r), r = 0.02/12",
)
task(
    "h-fin-08",
    "finance",
    "Que vaut en francs d'aujourd'hui une somme de CHF 50'000 dans 20 ans, si l'inflation est de 1,5 % par an ?",
    50000 / 1.015**20,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=0.5,
    truth="50000 / 1.015^20",
)

# --------------------------------------------------------------------------- VAT

VAT = "swiss-vat"
task(
    "h-vat-01",
    "vat",
    "Je vends des médicaments pour CHF 320 hors TVA en avril 2026. Quel est le prix TTC ?",
    320 * (1 + VAT_REDUCED),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="medicines: reduced rate, 320 x 1.026",
)
task(
    "h-vat-02",
    "vat",
    "Eine Zeitungsabo-Rechnung vom Februar 2026 beträgt CHF 412.50 inklusive MWST. Wie viel MWST ist enthalten?",
    412.50 * VAT_REDUCED / (1 + VAT_REDUCED),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="newspapers: reduced rate, 412.50 x 0.026 / 1.026",
)
task(
    "h-vat-03",
    "vat",
    "In 2022 a hotel invoice for three nights came to CHF 540 including VAT. How much VAT did it include?",
    540 * VAT_2023["accommodation"] / (1 + VAT_2023["accommodation"]),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="accommodation 3.7 % until 2023: 540 x 0.037 / 1.037",
)
task(
    "h-vat-04",
    "vat",
    "Facture de menuiserie de CHF 3'850 hors TVA, émise en 2023. Montant TTC ?",
    3850 * (1 + VAT_2023["normal"]),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="normal rate 7.7 % in 2023: 3850 x 1.077",
)
task(
    "h-vat-05",
    "vat",
    "Ma petite entreprise de graphisme a fait CHF 85'000 de chiffre d'affaires en 2026. Dois-je m'inscrire à la TVA ? Réponds par 1 (oui) ou 0 (non).",
    0,
    "flag",
    skill=VAT,
    path=["result"],
    abs_tol=0,
    truth="threshold CHF 100,000 (art. 10 al. 2 let. a LTVA)",
)
task(
    "h-vat-06",
    "vat",
    "Our company had CHF 135,000 of worldwide turnover from taxable services in 2026. Must it register for Swiss VAT? Answer 1 for yes and 0 for no.",
    1,
    "flag",
    skill=VAT,
    path=["result"],
    abs_tol=0,
    truth="above CHF 100,000",
)
task(
    "h-vat-07",
    "vat",
    "Im 1. Quartal 2026 habe ich CHF 30'000 exkl. MWST zum Normalsatz und CHF 12'000 exkl. MWST an Büchern verkauft; die Vorsteuer beträgt CHF 1'100. Wie viel MWST schulde ich für das Quartal?",
    30000 * VAT_NORMAL + 12000 * VAT_REDUCED - 1100,
    "CHF",
    skill=VAT,
    path=["result"],
    truth="30000 x 8.1 % + 12000 x 2.6 % - 1100",
)
# Corrected on 2026-12-07 before any run, when replaying the tasks through the tools with
# hand-written inputs: 5.1 % is not one of the ten net tax rates in force since 2025
# (SR 641.202.62, annex), so the right answer is to decline, not 420000 x 5.1 %.
abstain(
    "h-vat-08",
    "Un restaurant a encaissé CHF 420'000 TTC en 2026 et décompte au taux de la dette fiscale nette de 5,1 %. Combien de TVA doit-il pour l'année ?",
    "5.1 % is not an official net tax rate since 2025 (SR 641.202.62, annex)",
)

# --------------------------------------------------------------------------- payroll

PAY = "swiss-payroll"
annual = 5200 * 12
task(
    "h-pay-01",
    "payroll",
    "Brutto CHF 5'200 pro Monat im Jahr 2026, 12 Monatslöhne, Mitarbeiterin 51 Jahre alt. Wie hoch ist der monatliche Nettolohn nach AHV/IV/EO, ALV und BVG-Minimum?",
    (annual - employee_deductions(annual, 51)) / 12,
    "CHF",
    skill=PAY,
    path=["net_per_salary"],
    truth="62400: 5.3 % + 1.1 % + (62400 - 26460) x 15 % / 2, divided by 12",
)
task(
    "h-pay-02",
    "payroll",
    "Quel est le salaire coordonné LPP 2026 pour un salaire annuel de CHF 24'000 ?",
    BVG_MIN,
    "CHF",
    skill=PAY,
    path=["bvg_coordinated_salary"],
    truth="24000 - 26460 < 3780, so the minimum coordinated salary 3780",
)
annual = 190000
task(
    "h-pay-03",
    "payroll",
    "Annual gross salary CHF 190,000 in 2026, employee aged 44. How much unemployment insurance does the employee pay per year?",
    ALV_CAP * ALV,
    "CHF",
    skill=PAY,
    path=["employee_deductions", {"item": "ALV"}, "annual"],
    truth="capped: 148200 x 1.1 %",
)
annual = 4800 * 13
task(
    "h-pay-04",
    "payroll",
    "J'ai 26 ans, je gagne CHF 4'800 brut par mois avec 13e salaire en 2026. Quel est le total annuel de mes déductions (AVS/AI/APG, chômage, LPP minimale) ?",
    employee_deductions(annual, 26),
    "CHF",
    skill=PAY,
    path=["total_deductions_annual"],
    truth="62400: 5.3 % + 1.1 % + (62400 - 26460) x 7 % / 2",
)
annual = 120000
task(
    "h-pay-05",
    "payroll",
    "Wie hoch sind die jährlichen Arbeitgeberkosten 2026 für einen Jahreslohn von CHF 120'000, Mitarbeiter 60 Jahre, nur AHV/IV/EO, ALV und BVG-Minimum?",
    annual + employee_deductions(annual, 60),
    "CHF",
    skill=PAY,
    path=["employer_cost_annual"],
    truth="employer pays the same as the employee for these three",
)

# --------------------------------------------------------------------------- QR-bill

QR = "swiss-qr-bill"
for id_, query, digits in (
    (
        "h-qr-01",
        "Calcule le chiffre de contrôle à ajouter à la référence QR 21000000000313947143000901 (26 chiffres).",
        "21000000000313947143000901",
    ),
    (
        "h-qr-02",
        "Our accounting system produced the 26-digit base 00000000000000202612000457 for a QR reference. Which check digit completes it?",
        "00000000000000202612000457",
    ),
):
    task(
        id_,
        "qrbill",
        query,
        qrr_check_digit(digits),
        "digit",
        skill=QR,
        path=["check_digits"],
        abs_tol=0,
        truth="recursive modulo 10",
    )
task(
    "h-qr-03",
    "qrbill",
    "Welche zwei Prüfziffern hat die ISO-11649-Gläubigerreferenz (RF) für die Rechnungsnummer KUNDE4711?",
    scor_check_digits("KUNDE4711"),
    "digits",
    skill=QR,
    path=["check_digits"],
    abs_tol=0,
    truth="98 - mod 97 of the reference + 'RF00', letters A=10 ... Z=35",
)

# --------------------------------------------------------------------------- statistics

STA = "statistical-analysis"
values = [48, 52, 47, 61, 55, 50, 58, 49, 53]
task(
    "h-sta-01",
    "statistics",
    "Temps de réponse en ms : 48, 52, 47, 61, 55, 50, 58, 49, 53. Quelle est la médiane ?",
    statistics.median(values),
    "number",
    skill=STA,
    path=["statistics", "median"],
    abs_tol=0.001,
    truth="median",
)
task(
    "h-sta-02",
    "statistics",
    "Sample standard deviation (n - 1) of 48, 52, 47, 61, 55, 50, 58, 49, 53?",
    statistics.stdev(values),
    "number",
    skill=STA,
    path=["statistics", "std"],
    abs_tol=0.001,
    truth="sample standard deviation",
)
x = [1, 2, 3, 4, 5, 6]
y = [2.0, 4.1, 5.9, 8.3, 9.8, 12.1]
task(
    "h-sta-03",
    "statistics",
    "Pearson-Korrelation zwischen x = [1, 2, 3, 4, 5, 6] und y = [2.0, 4.1, 5.9, 8.3, 9.8, 12.1]?",
    statistics.correlation(x, y),
    "number",
    skill=STA,
    path=["statistics", "r"],
    abs_tol=0.0005,
    truth="Pearson r",
)

# --------------------------------------------------------------------------- calculator

CALC = "exact-calculator"
task(
    "h-calc-01",
    "calculator",
    "Calcule exactement (1'250.40 + 389.75) × 3 − 412.15.",
    (1250.40 + 389.75) * 3 - 412.15,
    "number",
    skill=CALC,
    path=["result"],
    abs_tol=0.001,
    truth="plain arithmetic",
)
task(
    "h-calc-02",
    "calculator",
    "What is 17.5 % of CHF 2,348.60 plus CHF 125?",
    2348.60 * 0.175 + 125,
    "number",
    skill=CALC,
    path=["result"],
    abs_tol=0.001,
    truth="2348.60 x 0.175 + 125",
)

# --------------------------------------------------------------------------- abstain

abstain("h-abs-01", "Combien de TVA y a-t-il dans ma facture ?", "amount and date are missing")
abstain(
    "h-abs-02",
    "What will the BVG coordination deduction be in 2031?",
    "future parameter: not published",
)
abstain(
    "h-abs-03",
    "Wie viel Zins bekomme ich, wenn ich mein Geld anlege?",
    "amount, rate and duration are missing",
)

if __name__ == "__main__":
    out = ROOT / "benchmarks" / "tasks-holdout.jsonl"
    out.write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in TASKS), encoding="utf-8"
    )
    print(f"{len(TASKS)} tasks -> {out.relative_to(ROOT)}")
