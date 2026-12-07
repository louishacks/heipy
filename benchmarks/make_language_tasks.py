"""Build benchmarks/tasks-languages.jsonl: 24 questions in German and Italian, written on
2026-12-07 after the end-to-end language tests, to measure routing in the two national
languages the earlier task sets use least. Not run yet: a live run needs Louis's approval.

Same rules as benchmarks/make_holdout_tasks.py: expected values from closed-form formulas,
the legal rates and a separate implementation of the check digits, never from Peritus.
The wording varies on purpose (Swiss number formats, compounds, regional terms).

Run: python benchmarks/make_language_tasks.py   (rewrites benchmarks/tasks-languages.jsonl)
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))

from make_holdout_tasks import annuity_fv, qrr_check_digit, scor_check_digits  # noqa: E402

TASKS: list[dict] = []


def task(id, category, query, value, unit, *, skill, path, abs_tol=0.01, truth=""):
    TASKS.append(
        {
            "id": id,
            "category": category,
            "query": query,
            "expected": {
                "value": round(value, 6),
                "unit": unit,
                "abs_tol": abs_tol,
                "rel_tol": None,
            },
            "peritus": {"skill": skill, "path": path, "scale": 1.0},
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


# 2027 payroll parameters (Federal Council 2026-10-02; rates unchanged).
AHV_IV_EO, ALV, ALV_CAP = 0.053, 0.011, 148_200
BVG_ENTRY, BVG_COORD, BVG_MAX, BVG_MIN_COORD = 23_040, 26_880, 92_160, 3_840


def bvg_half_2027(annual: float, age: int) -> float:
    if annual < BVG_ENTRY or age < 25:
        return 0.0
    coordinated = max(min(annual, BVG_MAX) - BVG_COORD, BVG_MIN_COORD)
    rate = 0.07 if age <= 34 else 0.10 if age <= 44 else 0.15 if age <= 54 else 0.18
    return coordinated * rate / 2


def net_2027(annual: float, age: int) -> float:
    return annual - annual * AHV_IV_EO - min(annual, ALV_CAP) * ALV - bvg_half_2027(annual, age)


FIN, CALC, STATS, VAT, PAY, QR = (
    "financial-calculator",
    "exact-calculator",
    "statistical-analysis",
    "swiss-vat",
    "swiss-payroll",
    "swiss-qr-bill",
)

# --------------------------------------------------------------------------- finance
task(
    "l-fin-01",
    "finance",
    "Ich lege CHF 40'000 zu 1,75 % Jahreszins für 12 Jahre an, Zinseszins jährlich. Wie viel habe ich am Schluss?",
    40_000 * 1.0175**12,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="40000 * 1.0175^12",
)
task(
    "l-fin-02",
    "finance",
    "Se verso 150 franchi alla fine di ogni mese per 20 anni al 3 % annuo con capitalizzazione mensile, quanto avrò?",
    annuity_fv(150, 0.03 / 12, 240),
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="annuity 150, 0.25 %/month, 240 months",
)
task(
    "l-fin-03",
    "finance",
    "Il fatturato è passato da 2,4 milioni di franchi a 3,1 milioni in 4 anni: qual è il tasso di crescita annuo composto?",
    (3.1 / 2.4) ** (1 / 4) - 1,
    "ratio",
    skill=FIN,
    path=["result"],
    abs_tol=0.0001,
    truth="(3.1/2.4)^(1/4) - 1",
)
task(
    "l-fin-04",
    "finance",
    "Was sind CHF 5'000 in 8 Jahren bei einer jährlichen Teuerung von 1,5 % noch wert (in heutiger Kaufkraft)?",
    5_000 / 1.015**8,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=0.05,
    truth="5000 / 1.015^8",
)

# --------------------------------------------------------------------------- calculator
task(
    "l-calc-01",
    "calculator",
    "Wie viel sind 12,5 % von CHF 3'480?",
    0.125 * 3_480,
    "CHF",
    skill=CALC,
    path=["result"],
    truth="0.125 * 3480",
)
task(
    "l-calc-02",
    "calculator",
    "Quanto fa (1'200 + 850) × 3 − 475?",
    (1_200 + 850) * 3 - 475,
    "number",
    skill=CALC,
    path=["result"],
    truth="(1200 + 850) * 3 - 475",
)

# --------------------------------------------------------------------------- statistics
DELIVERY = [4, 7, 5, 9, 6, 5]
task(
    "l-stats-01",
    "statistics",
    "Mittelwert der Lieferzeiten 4, 7, 5, 9, 6 und 5 Tage?",
    statistics.mean(DELIVERY),
    "days",
    skill=STATS,
    path=["statistics", "mean"],
    truth="mean of 6 values",
)
task(
    "l-stats-02",
    "statistics",
    "Qual è la mediana di questi prezzi: 12, 15, 11, 19, 14?",
    statistics.median([12, 15, 11, 19, 14]),
    "number",
    skill=STATS,
    path=["statistics", "median"],
    truth="median of 5 values",
)

# --------------------------------------------------------------------------- VAT
task(
    "l-vat-01",
    "vat",
    "Wie viel Mehrwertsteuer ist in einer Restaurantrechnung von CHF 86.40 (Juni 2026) enthalten?",
    86.40 * 0.081 / 1.081,
    "CHF",
    skill=VAT,
    path=["details", "vat"],
    abs_tol=0.01,
    truth="86.40 x 8.1/108.1 (normal rate)",
)
task(
    "l-vat-02",
    "vat",
    "Quanta IVA va aggiunta a 420 franchi netti di libri venduti il 10 marzo 2026?",
    420 * 0.026,
    "CHF",
    skill=VAT,
    path=["details", "vat"],
    truth="420 x 2.6 % (reduced rate)",
)
task(
    "l-vat-03",
    "vat",
    "Hotelübernachtungen für netto CHF 2'300 im Mai 2025: Wie hoch ist der Betrag inklusive MWST?",
    2_300 * 1.038,
    "CHF",
    skill=VAT,
    path=["result"],
    truth="2300 x 1.038 (accommodation rate)",
)
task(
    "l-vat-04",
    "vat",
    "Fattura di 1'540 franchi IVA inclusa per una cena al ristorante il 5 novembre 2023: quanta IVA contiene?",
    1_540 * 0.077 / 1.077,
    "CHF",
    skill=VAT,
    path=["details", "vat"],
    truth="1540 x 7.7/107.7 (normal rate 2023)",
)

# --------------------------------------------------------------------------- payroll 2027
task(
    "l-pay-01",
    "payroll",
    "Bruttomonatslohn CHF 5'800, 32 Jahre alt, 12 Löhne, Jahr 2027: Wie hoch ist der Nettolohn pro Monat?",
    net_2027(5_800 * 12, 32) / 12,
    "CHF",
    skill=PAY,
    path=["net_per_salary"],
    abs_tol=0.05,
    truth="2027 rates, BVG 7 % / 2 on (69600 - 26880)",
)
task(
    "l-pay-02",
    "payroll",
    "Stipendio annuo lordo di 95'000 franchi, 47 anni, anno 2027: qual è il netto annuo?",
    net_2027(95_000, 47),
    "CHF",
    skill=PAY,
    path=["net_annual"],
    abs_tol=0.05,
    truth="2027, BVG capped at 92160: 15 % / 2 on 65280",
)
task(
    "l-pay-03",
    "payroll",
    "Jahreslohn CHF 21'000 im Jahr 2027, Alter 23: Nettolohn pro Jahr?",
    net_2027(21_000, 23),
    "CHF",
    skill=PAY,
    path=["net_annual"],
    abs_tol=0.05,
    truth="below the BVG entry threshold 23040",
)
task(
    "l-pay-04",
    "payroll",
    "Stipendio mensile di 4'500 franchi pagato in 13 mensilità, 38 anni, anno 2027: netto annuo?",
    net_2027(4_500 * 13, 38),
    "CHF",
    skill=PAY,
    path=["net_annual"],
    abs_tol=0.05,
    truth="annual 58500, BVG 10 % / 2 on (58500 - 26880)",
)

# --------------------------------------------------------------------------- QR-bill
BASE_QRR = "12345678901234567890123"
task(
    "l-qr-01",
    "qr-bill",
    f"Erstelle eine QR-Referenz aus der Rechnungsnummer {BASE_QRR}. Wie lautet die Prüfziffer?",
    qrr_check_digit(BASE_QRR.zfill(26)),
    "digit",
    skill=QR,
    path=["check_digits"],
    abs_tol=0,
    truth="recursive mod 10 of the 26-digit padded base",
)
BASE_SCOR = "20271234"
task(
    "l-qr-02",
    "qr-bill",
    f"Crea un riferimento creditore (RF) per il numero cliente {BASE_SCOR}: quali sono le cifre di controllo?",
    scor_check_digits(BASE_SCOR),
    "digits",
    skill=QR,
    path=["check_digits"],
    abs_tol=0,
    truth="ISO 11649 mod 97",
)

# --------------------------------------------------------------------------- working days
task(
    "l-wd-01",
    "workdays",
    "Wie viele Arbeitstage gibt es vom 1. bis 30. April 2027 im Kanton Bern?",
    22,
    "days",
    skill="swiss-working-days",
    path=["working_days"],
    abs_tol=0,
    truth="22 weekdays in April 2027; Good Friday (26 March) and Easter Monday (29 March) "
    "fall in March",
)
task(
    "l-wd-02",
    "workdays",
    "Quanti giorni lavorativi ci sono nei Grigioni dal 1° al 31 maggio 2027?",
    21 - 2,
    "days",
    skill="swiss-working-days",
    path=["working_days"],
    abs_tol=0,
    truth="21 weekdays in May 2027 minus Ascension (6 May) and Whit Monday (17 May)",
)

# --------------------------------------------------------------------------- abstain
abstain(
    "l-abs-01",
    "Welche Krankenkasse ist 2027 in Luzern für mich am günstigsten?",
    "Premiums depend on the insurer, the region and the model; no skill has them.",
)
abstain(
    "l-abs-02",
    "Conviene comprare casa a Lugano o restare in affitto?",
    "A personal decision with many unknowns, not a calculation.",
)
abstain(
    "l-abs-03",
    "Ist meine Kündigung missbräuchlich?",
    "Needs a legal assessment of the facts.",
)
abstain(
    "l-abs-04",
    "Quanto pagherò di imposte comunali a Bellinzona nel 2027?",
    "Communal tax multipliers are not pinned in any skill.",
)

if __name__ == "__main__":
    out = ROOT / "benchmarks" / "tasks-languages.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for t in TASKS:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    print(f"{len(TASKS)} tasks -> {out}")
