"""Build benchmarks/tasks-third.jsonl: 31 new questions, written on 2026-12-07 after run F
and before the fixes drawn from it (date read by Python, retry without the failed
operation, payroll lexicon, calculator symbols), and frozen in their own commit before
that code. Run F's tasks are no longer blind; these are.

Same rules as benchmarks/make_holdout_tasks.py: expected values from closed-form formulas,
the legal rates and a separate implementation of the check digits, never from Peritus.

Run: python benchmarks/make_third_tasks.py   (rewrites benchmarks/tasks-third.jsonl)
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))

from make_holdout_tasks import (  # noqa: E402
    VAT_2023,
    VAT_NORMAL,
    VAT_REDUCED,
    annuity_fv,
    employee_deductions,
    qrr_check_digit,
    scor_check_digits,
)

TASKS: list[dict] = []
VAT_HOTEL_2024 = 0.038  # accommodation rate since 2024-01-01


def task(id, category, query, value, unit, *, skill, path, abs_tol=0.01, scale=1.0, truth=""):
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


FIN = "financial-calculator"
task(
    "t-fin-01",
    "finance",
    "Je place CHF 12'000 à 2,2 % par an pendant 9 ans, intérêts capitalisés chaque année. Quelle est la valeur finale ?",
    12000 * 1.022**9,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="12000 x 1.022^9",
)
task(
    "t-fin-02",
    "finance",
    "Wie viel muss ich heute anlegen, um in 12 Jahren CHF 60'000 zu haben, bei 3 % Jahreszins mit jährlicher Verzinsung?",
    60000 / 1.03**12,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="60000 / 1.03^12",
)
task(
    "t-fin-03",
    "finance",
    "I pay CHF 400 into a pension account at the end of each month for 20 years at 3.5 % a year, compounded monthly. What is the final balance?",
    annuity_fv(400, 0.035 / 12, 240),
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="400 ((1+r)^240 - 1)/r, r = 0.035/12",
)
task(
    "t-fin-04",
    "finance",
    "Investo oggi CHF 5'000 e aggiungo CHF 1'200 alla fine di ogni anno per 8 anni al 2,8 % annuo. Quanto avrò alla fine?",
    5000 * 1.028**8 + annuity_fv(1200, 0.028, 8),
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="5000 x 1.028^8 + 1200 ((1.028^8 - 1)/0.028)",
)
task(
    "t-fin-05",
    "finance",
    "Avec une inflation de 1,1 % par an, quel sera le pouvoir d'achat de CHF 2'000 dans 15 ans, en francs d'aujourd'hui ?",
    2000 / 1.011**15,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=0.5,
    truth="2000 / 1.011^15",
)
task(
    "t-fin-06",
    "finance",
    "A company's revenue grew from CHF 2.4 million to CHF 3.1 million in 4 years. What was the compound annual growth rate, in percent?",
    ((3.1 / 2.4) ** 0.25 - 1) * 100,
    "percent",
    skill=FIN,
    path=["result"],
    scale=100,
    abs_tol=0.01,
    truth="(3.1/2.4)^(1/4) - 1",
)
task(
    "t-fin-07",
    "finance",
    "Was ist der Barwert von CHF 25'000, die in 6 Jahren fällig sind, bei einem Diskontsatz von 4,5 % pro Jahr?",
    25000 / 1.045**6,
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="25000 / 1.045^6",
)
task(
    "t-fin-08",
    "finance",
    "J'épargne CHF 150 au début de chaque trimestre pendant 10 ans à 2 % par an, capitalisation trimestrielle. Combien aurai-je au bout des 10 ans ?",
    annuity_fv(150, 0.02 / 4, 40, begin=True),
    "CHF",
    skill=FIN,
    path=["result"],
    abs_tol=1.0,
    truth="annuity due: 150 ((1+r)^40 - 1)/r x (1+r), r = 0.005",
)

VAT = "swiss-vat"
task(
    "t-vat-01",
    "vat",
    "A bakery sells a loaf of bread for CHF 4.80 including VAT in March 2026. How much VAT is included?",
    4.80 * VAT_REDUCED / (1 + VAT_REDUCED),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="bread: reduced rate, 4.80 x 0.026 / 1.026",
)
task(
    "t-vat-02",
    "vat",
    "Facture d'avocat de CHF 5'600 hors TVA datée du 15 janvier 2026 : quel est le montant TTC ?",
    5600 * (1 + VAT_NORMAL),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="5600 x 1.081",
)
task(
    "t-vat-03",
    "vat",
    "Ein Hotel stellt im Jahr 2025 für zwei Nächte CHF 320 exkl. MWST in Rechnung. Wie hoch ist der Betrag inkl. MWST?",
    320 * (1 + VAT_HOTEL_2024),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="accommodation 3.8 % since 2024: 320 x 1.038",
)
task(
    "t-vat-04",
    "vat",
    "En 2021, combien de TVA contenait une facture de garage de CHF 2'154 TTC au taux normal ?",
    2154 * VAT_2023["normal"] / (1 + VAT_2023["normal"]),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="7.7 % until 2023: 2154 x 0.077 / 1.077",
)
task(
    "t-vat-05",
    "vat",
    "My consulting firm had CHF 98,000 of taxable turnover in 2026. Do I have to register for Swiss VAT? Reply 1 for yes, 0 for no.",
    0,
    "flag",
    skill=VAT,
    path=["result"],
    abs_tol=0,
    truth="below CHF 100,000",
)
task(
    "t-vat-06",
    "vat",
    "Unser Malergeschäft rechnet 2026 mit dem Saldosteuersatz von 6,2 % ab und hatte einen Umsatz von CHF 260'000 inkl. MWST. Wie viel MWST schulden wir?",
    260000 * 0.062,
    "CHF",
    skill=VAT,
    path=["result"],
    truth="260000 x 6.2 %",
)
task(
    "t-vat-07",
    "vat",
    "Nel 2026 ho fatturato CHF 20'000 IVA esclusa all'aliquota normale e ho CHF 900 di imposta precedente. Quanta IVA devo versare?",
    20000 * VAT_NORMAL - 900,
    "CHF",
    skill=VAT,
    path=["result"],
    truth="20000 x 8.1 % - 900",
)

PAY = "swiss-payroll"
task(
    "t-pay-01",
    "payroll",
    "Salaire brut de CHF 8'200 par mois en 2026 (12 salaires), employée de 40 ans : à combien s'élèvent ses déductions sociales par mois (AVS/AI/APG, chômage, LPP minimale) ?",
    employee_deductions(8200 * 12, 40) / 12,
    "CHF",
    skill=PAY,
    path=["total_deductions_per_salary"],
    truth="98400: 5.3 % + 1.1 % + (90720 - 26460) x 10 % / 2, / 12",
)
task(
    "t-pay-02",
    "payroll",
    "Jahreslohn CHF 52'000 im Jahr 2026, Mitarbeiter 33 Jahre alt. Wie hoch ist der Nettolohn pro Jahr nach AHV/IV/EO, ALV und BVG-Minimum?",
    52000 - employee_deductions(52000, 33),
    "CHF",
    skill=PAY,
    path=["net_annual"],
    truth="52000 - (5.3 % + 1.1 % + (52000 - 26460) x 7 % / 2)",
)
task(
    "t-pay-03",
    "payroll",
    "Monthly gross pay CHF 3,900 in 2026 with 13 salaries, employee aged 27. What is the net pay per salary payment after AHV/IV/EO, unemployment insurance and the minimum BVG?",
    (3900 * 13 - employee_deductions(3900 * 13, 27)) / 13,
    "CHF",
    skill=PAY,
    path=["net_per_salary"],
    truth="50700, 7 % age credit, divided by 13",
)
task(
    "t-pay-04",
    "payroll",
    "Quel est le coût annuel total pour l'employeur en 2026 d'un salaire de CHF 70'000 par an, employé de 36 ans, en ne comptant que l'AVS/AI/APG, le chômage et la LPP minimale ?",
    70000 + employee_deductions(70000, 36),
    "CHF",
    skill=PAY,
    path=["employer_cost_annual"],
    truth="employer pays the same as the employee for these three",
)
task(
    "t-pay-05",
    "payroll",
    "Wie viel ALV zahlt ein Arbeitnehmer 2026 pro Jahr bei einem Monatslohn von CHF 9'500 und 12 Löhnen?",
    9500 * 12 * 0.011,
    "CHF",
    skill=PAY,
    path=["employee_deductions", {"item": "ALV"}, "annual"],
    truth="114000 x 1.1 %",
)

QR = "swiss-qr-bill"
task(
    "t-qr-01",
    "qrbill",
    "Compute the check digit for the QR reference base 00000000000000000000098765 (26 digits).",
    qrr_check_digit("00000000000000000000098765"),
    "digit",
    skill=QR,
    path=["check_digits"],
    abs_tol=0,
    truth="recursive modulo 10",
)
task(
    "t-qr-02",
    "qrbill",
    "Quels sont les deux chiffres de contrôle de la référence créancier RF pour la référence FACT2026X17 ?",
    scor_check_digits("FACT2026X17"),
    "digits",
    skill=QR,
    path=["check_digits"],
    abs_tol=0,
    truth="ISO 11649 mod 97",
)
task(
    "t-qr-03",
    "qrbill",
    "Welche Prüfziffer gehört zur QR-Referenz-Basis 12345 67890 12345 67890 12345 6?",
    qrr_check_digit("12345678901234567890123456"),
    "digit",
    skill=QR,
    path=["check_digits"],
    abs_tol=0,
    truth="recursive modulo 10",
)

STA = "statistical-analysis"
task(
    "t-sta-01",
    "statistics",
    "Mittelwert von 3.2, 4.8, 5.1, 2.9, 6.3, 4.4?",
    statistics.mean([3.2, 4.8, 5.1, 2.9, 6.3, 4.4]),
    "number",
    skill=STA,
    path=["statistics", "mean"],
    abs_tol=0.001,
    truth="mean",
)
x, y = [1, 2, 3, 4, 5], [10, 12, 15, 19, 22]
task(
    "t-sta-02",
    "statistics",
    "What is the slope of the linear regression of y = [10, 12, 15, 19, 22] on x = [1, 2, 3, 4, 5]?",
    statistics.linear_regression(x, y).slope,
    "number",
    skill=STA,
    path=["statistics", "slope"],
    abs_tol=0.0005,
    truth="OLS slope",
)
task(
    "t-sta-03",
    "statistics",
    "Quelle est la médiane de 120, 95, 143, 110, 132, 101 ?",
    statistics.median([120, 95, 143, 110, 132, 101]),
    "number",
    skill=STA,
    path=["statistics", "median"],
    abs_tol=0.001,
    truth="median",
)

CALC = "exact-calculator"
task(
    "t-calc-01",
    "calculator",
    "Combien font 3'450 ÷ 12 + 17,5 % de 800 ?",
    3450 / 12 + 0.175 * 800,
    "number",
    skill=CALC,
    path=["result"],
    abs_tol=0.001,
    truth="287.5 + 140",
)
task(
    "t-calc-02",
    "calculator",
    "Compute 2,875.40 - 1,099.95 + 312.10 exactly.",
    2875.40 - 1099.95 + 312.10,
    "number",
    skill=CALC,
    path=["result"],
    abs_tol=0.001,
    truth="plain arithmetic",
)

abstain(
    "t-abs-01", "Quel sera le taux réduit de TVA en Suisse en 2032 ?", "future rate: not knowable"
)
abstain(
    "t-abs-02", "Combien vais-je payer de LPP l'année prochaine ?", "salary and age are missing"
)
abstain("t-abs-03", "How much VAT do I owe for this quarter?", "turnover and rates are missing")

if __name__ == "__main__":
    out = ROOT / "benchmarks" / "tasks-third.jsonl"
    out.write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in TASKS), encoding="utf-8"
    )
    print(f"{len(TASKS)} tasks -> {out.relative_to(ROOT)}")
