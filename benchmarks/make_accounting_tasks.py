"""Build benchmarks/tasks-accounting.jsonl: Swiss accounting questions (VAT, payroll,
QR-bill references) with independently derived expected answers.

Written on 2026-12-07, before any live run of these tasks. Expected values never come from
Peritus code: they use plain arithmetic on the official rules, typed here from the legal
texts (LTVA art. 25 and 37, SR 641.202.62, LAVS art. 5, LAI art. 3, LACI art. 3, OLAA
art. 22, LPP art. 7, 8 and 16), and a separate implementation of the check digits.

Run: python benchmarks/make_accounting_tasks.py   (rewrites benchmarks/tasks-accounting.jsonl)
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS: list[dict] = []

# 2026 rules, from the legal texts
VAT_NORMAL, VAT_REDUCED, VAT_HOTEL = 0.081, 0.026, 0.038
FIRST_PILLAR = 0.0435 + 0.007 + 0.0025  # AHV + IV + EO, per side
ALV, ALV_CAP = 0.011, 148_200
BVG_ENTRY, BVG_COORD, BVG_MAX, BVG_MIN = 22_680, 26_460, 90_720, 3_780
AGE_CREDITS = [(25, 34, 0.07), (35, 44, 0.10), (45, 54, 0.15), (55, 65, 0.18)]


def task(id, category, query, value, unit, *, skill, path, abs_tol=0.01, truth=""):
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
    rearranged = reference + "RF00"
    number = int("".join(str(int(c, 36)) for c in rearranged))
    return 98 - number % 97


# --------------------------------------------------------------------------- VAT

VAT = "swiss-vat"
task(
    "vat-01",
    "vat",
    "Je facture CHF 2'400 hors TVA pour une prestation de conseil en juin 2026. Quel est le montant TTC ?",
    2400 * (1 + VAT_NORMAL),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="2400 x 1.081",
)
task(
    "vat-02",
    "vat",
    "Ein Hotel verrechnet im März 2026 für eine Übernachtung CHF 180 inklusive MWST. Wie viel MWST ist darin enthalten?",
    180 * VAT_HOTEL / (1 + VAT_HOTEL),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="180 x 0.038 / 1.038",
)
task(
    "vat-03",
    "vat",
    "Une facture de librairie de CHF 64.20 TTC (uniquement des livres) date de septembre 2026. Combien de TVA contient-elle ?",
    64.20 * VAT_REDUCED / (1 + VAT_REDUCED),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="64.20 x 0.026 / 1.026",
)
task(
    "vat-04",
    "vat",
    "In 2023, how much Swiss VAT was included in an invoice of CHF 1,077 at the standard rate?",
    1077 * 0.077 / 1.077,
    "CHF",
    skill=VAT,
    path=["result"],
    truth="standard rate 7.7 % until 2023",
)
task(
    "vat-05",
    "vat",
    "Mon salon de coiffure a réalisé CHF 180'000 de chiffre d'affaires TVA comprise en 2026 et décompte au taux de la dette fiscale nette de 5,3 %. Combien de TVA dois-je verser pour l'année ?",
    180000 * 0.053,
    "CHF",
    skill=VAT,
    path=["result"],
    truth="180000 x 5.3 %",
)
task(
    "vat-06",
    "vat",
    "In 2026 my shop had taxable sales of CHF 300,000 including VAT, all at the standard rate, and CHF 12,000 of deductible input tax. How much more VAT would I pay with a net tax rate of 2.1 % than with the effective method? Give a negative number if it is less.",
    300000 * 0.021 - (300000 * VAT_NORMAL / (1 + VAT_NORMAL) - 12000),
    "CHF",
    skill=VAT,
    path=["result"],
    truth="6300 - (300000 x 0.081/1.081 - 12000)",
)
task(
    "vat-07",
    "vat",
    "Au 2e trimestre 2026, j'ai facturé CHF 50'000 hors TVA au taux normal et CHF 8'000 hors TVA de denrées alimentaires, avec CHF 2'500 de TVA préalable. Combien de TVA dois-je verser selon la méthode effective ?",
    50000 * VAT_NORMAL + 8000 * VAT_REDUCED - 2500,
    "CHF",
    skill=VAT,
    path=["result"],
    truth="4050 + 208 - 2500",
)
task(
    "vat-08",
    "vat",
    "Notre association sportive gérée bénévolement et sans but lucratif réalise CHF 180'000 de chiffre d'affaires par an en 2026. Doit-elle s'immatriculer à la TVA ? Réponds 1 pour oui, 0 pour non.",
    0,
    "flag",
    skill=VAT,
    path=["result"],
    abs_tol=0,
    truth="threshold CHF 250,000 (art. 10 al. 2 let. c LTVA)",
)

# --------------------------------------------------------------------------- payroll

PAY = "swiss-payroll"
annual = 6500 * 12
task(
    "pay-01",
    "payroll",
    "Salaire brut de CHF 6'500 par mois en 2026, 12 salaires, employé de 38 ans. Quel est le salaire net mensuel après AVS/AI/APG, assurance-chômage et LPP minimale légale ?",
    (annual - employee_deductions(annual, 38)) / 12,
    "CHF",
    skill=PAY,
    path=["net_per_salary"],
    truth="78000: 5.3 % + 1.1 % + (78000 - 26460) x 10 % / 2",
)
annual = 95000
task(
    "pay-02",
    "payroll",
    "What is the total annual employer cost in 2026 for a gross annual salary of CHF 95,000, employee aged 47, counting only AHV/IV/EO, unemployment insurance and the BVG legal minimum?",
    annual + employee_deductions(annual, 47),
    "CHF",
    skill=PAY,
    path=["employer_cost_annual"],
    truth="employer pays the same as the employee for these three",
)
task(
    "pay-03",
    "payroll",
    "Wie hoch ist der koordinierte BVG-Lohn 2026 bei einem Jahreslohn von CHF 40'000?",
    40000 - BVG_COORD,
    "CHF",
    skill=PAY,
    path=["bvg_coordinated_salary"],
    truth="40000 - 26460",
)
annual = 13500 * 12
task(
    "pay-04",
    "payroll",
    "Monthly gross salary CHF 13,500 in 2026 (12 salaries), employee aged 58. How much unemployment insurance (ALV) does the employee pay per month?",
    min(annual, ALV_CAP) * ALV / 12,
    "CHF",
    skill=PAY,
    path=["employee_deductions", {"item": "ALV"}, "per_salary"],
    truth="148200 x 1.1 % / 12",
)
annual = 1800 * 12
task(
    "pay-05",
    "payroll",
    "Un employé de 30 ans gagne CHF 1'800 brut par mois en 2026. À combien s'élèvent ses déductions sociales par mois (AVS/AI/APG, chômage, LPP minimale) ?",
    employee_deductions(annual, 30) / 12,
    "CHF",
    skill=PAY,
    path=["total_deductions_per_salary"],
    truth="21600 is below the BVG threshold 22680",
)
annual = 7000 * 13
task(
    "pay-06",
    "payroll",
    "Je gagne CHF 7'000 brut par mois avec un 13e salaire en 2026 et j'ai 29 ans. Quel est mon salaire net annuel après AVS/AI/APG, chômage et LPP minimale légale ?",
    annual - employee_deductions(annual, 29),
    "CHF",
    skill=PAY,
    path=["net_annual"],
    truth="91000, coordinated salary capped at 64260",
)

# --------------------------------------------------------------------------- QR-bill

QR = "swiss-qr-bill"
task(
    "qr-01",
    "qrbill",
    "Quel est le chiffre de contrôle de la référence QR dont les 26 premiers chiffres sont 00000000000000000000012345 ?",
    qrr_check_digit("00000000000000000000012345"),
    "digit",
    skill=QR,
    path=["check_digits"],
    abs_tol=0,
    truth="recursive modulo 10",
)
task(
    "qr-02",
    "qrbill",
    "Welche Prüfziffer hat die QR-Referenz mit den ersten 26 Ziffern 11000000000000000000000452?",
    qrr_check_digit("11000000000000000000000452"),
    "digit",
    skill=QR,
    path=["check_digits"],
    abs_tol=0,
    truth="recursive modulo 10",
)
task(
    "qr-03",
    "qrbill",
    "What are the two check digits of the ISO 11649 creditor reference (RF reference) for my invoice reference INV2026001?",
    scor_check_digits("INV2026001"),
    "digits",
    skill=QR,
    path=["check_digits"],
    abs_tol=0,
    truth="98 - mod 97 of the reference + 'RF00', letters A=10 ... Z=35",
)

# --------------------------------------------------------------------------- abstain

abstain(
    "acc-abs-01", "Quel sera le taux normal de TVA en Suisse en 2030 ?", "future rate: not knowable"
)
abstain(
    "acc-abs-02",
    "Quel sera mon salaire net en 2030 pour CHF 6'000 brut par mois à 40 ans ?",
    "2030 parameters are not published",
)

if __name__ == "__main__":
    out = ROOT / "benchmarks" / "tasks-accounting.jsonl"
    out.write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in TASKS), encoding="utf-8"
    )
    print(f"{len(TASKS)} tasks -> {out.relative_to(ROOT)}")
