"""Build benchmarks/tasks-wave1.jsonl: questions for the first wave of showcase skills
(rent adjustment, AHV/BVG pension estimate, payroll with the 2027 parameters).

Written on 2026-12-07, before the code of these skills and before any live run. Expected
values never come from Peritus code: they use plain arithmetic on rules typed here from
the official texts:

- reference mortgage rate history: Federal Office for Housing (bwo.admin.ch, page
  "Evolution du taux de référence", published 2026-12-01);
- OBLF art. 13 al. 1 let. c (+3 % of the rent per +0.25 point below 5 %), BWO FAQ
  (a -0.25 point change gives a 2.91 % reduction, i.e. 1 - 1/1.03), OBLF art. 16
  (inflation at most 40 % of the CPI rise);
- LAVS art. 34 (pension formula), art. 34ter (13th pension), art. 21 and the AVS 21
  transitional reference ages for women; LPP art. 8, 14, 15, 16;
- 2027 amounts: Federal Council 2026-10-02 (minimum pension 1,280, BVG 23,040 / 26,880 /
  92,160 / 3,840) and 2026-11-04 (BVG minimum interest 2 %); contribution rates unchanged.

Run: python benchmarks/make_wave1_tasks.py   (rewrites benchmarks/tasks-wave1.jsonl)
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS: list[dict] = []

# --------------------------------------------------------------------------- rules


def rate_effect(basis: float, current: float) -> float:
    """Rent change from the reference rate, as a ratio (below 5 %)."""
    steps = round((current - basis) / 0.25)
    if steps >= 0:
        return 0.03 * steps
    return 1 / (1 + 0.03 * -steps) - 1


MIN_PENSION = {2026: 1260, 2027: 1280}


def ahv_full_monthly(average_income: float, year: int) -> float:
    m = MIN_PENSION[year]
    if average_income <= 12 * m:
        return m
    if average_income >= 72 * m:
        return 2 * m
    if average_income <= 36 * m:
        return m * 74 / 100 + average_income * 13 / 600
    return m * 104 / 100 + average_income * 8 / 600


FIRST_PILLAR = 0.0435 + 0.007 + 0.0025
ALV, ALV_CAP = 0.011, 148_200
BVG_2027 = {"entry": 23_040, "coord": 26_880, "max": 92_160, "min": 3_840}
AGE_CREDITS = [(25, 34, 0.07), (35, 44, 0.10), (45, 54, 0.15), (55, 65, 0.18)]


def coordinated(annual: float, b: dict) -> float:
    return max(min(annual, b["max"]) - b["coord"], b["min"]) if annual > b["entry"] else 0.0


def credit(age: int) -> float:
    return next((r for lo, hi, r in AGE_CREDITS if lo <= age <= hi), 0.0)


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


# --------------------------------------------------------------------------- rent

RENT = "swiss-rent-adjustment"
task(
    "w1-rent-01",
    "rent",
    "Mon loyer net est de CHF 1'850 par mois et il est basé sur un taux de référence de "
    "1,75 %. Le taux est de 1,25 % en décembre 2026 : à combien peut descendre mon loyer ?",
    1850 * (1 + rate_effect(1.75, 1.25)),
    "CHF",
    skill=RENT,
    path=["new_rent"],
    truth="1850 / 1.06 (two quarter points down)",
)
task(
    "w1-rent-02",
    "rent",
    "Meine Nettomiete von CHF 2'400 wurde im Januar 2024 festgelegt (Referenzzinssatz damals). "
    "Wie hoch darf sie im Dezember 2026 höchstens noch sein, nur wegen des Referenzzinssatzes?",
    2400 * (1 + rate_effect(1.75, 1.25)),
    "CHF",
    skill=RENT,
    path=["new_rent"],
    truth="reference rate 1.75 % on 2024-01 (since 2023-12-02), 1.25 % on 2026-12 -> 2400 / 1.06",
)
task(
    "w1-rent-03",
    "rent",
    "Loyer net CHF 1'600, fixé sur un taux de référence de 1,5 % quand l'indice des prix était "
    "à 104,0 points. Aujourd'hui (décembre 2026) le taux est à 1,25 % et l'indice à 107,1. "
    "Quel nouveau loyer, en tenant compte du renchérissement ?",
    1600 * (1 + rate_effect(1.5, 1.25) + 0.4 * (107.1 / 104.0 - 1)),
    "CHF",
    skill=RENT,
    path=["new_rent"],
    truth="1600 x (1 - 0.029126 + 0.4 x (107.1/104 - 1)); percentages added, as rent "
    "calculators do",
)
task(
    "w1-rent-04",
    "rent",
    "My landlord raises my rent in January 2024 because of the reference rate. My net rent of "
    "CHF 1,500 was based on 1.25 %. By how much may it rise at most per month?",
    1500 * rate_effect(1.25, 1.75),
    "CHF",
    skill=RENT,
    path=["change_amount"],
    truth="1.25 -> 1.75 %: 2 quarter points x 3 % = 6 % of 1500",
)
task(
    "w1-rent-05",
    "rent",
    "Il mio affitto netto di CHF 1'300 si basa su un tasso di riferimento del 2 %. Di quanti "
    "franchi al mese può diminuire con il tasso di dicembre 2026?",
    1300 * rate_effect(2.0, 1.25),
    "CHF",
    skill=RENT,
    path=["change_amount"],
    truth="2.00 -> 1.25 %: 1300 x (1/1.09 - 1) (negative: a reduction)",
)

# --------------------------------------------------------------------------- pension

PENSION = "swiss-pension-estimate"
task(
    "w1-pen-01",
    "pension",
    "Avec un revenu annuel moyen de CHF 60'000 et une carrière complète, quelle rente AVS "
    "mensuelle toucherais-je en 2027 ?",
    ahv_full_monthly(60000, 2027),
    "CHF",
    skill=PENSION,
    path=["ahv_monthly"],
    abs_tol=0.5,
    truth="LAVS art. 34: 104/100 x 1280 + 8/600 x 60000",
)
task(
    "w1-pen-02",
    "pension",
    "Durchschnittliches Jahreseinkommen CHF 40'000, volle Beitragsdauer: wie hoch ist die "
    "monatliche AHV-Rente im Jahr 2026?",
    ahv_full_monthly(40000, 2026),
    "CHF",
    skill=PENSION,
    path=["ahv_monthly"],
    abs_tol=0.5,
    truth="LAVS art. 34: 74/100 x 1260 + 13/600 x 40000",
)
task(
    "w1-pen-03",
    "pension",
    "Mon revenu annuel moyen est de CHF 110'000 et je n'ai aucune lacune de cotisation. "
    "Combien recevrai-je d'AVS sur toute l'année 2027, 13e rente comprise ?",
    2 * MIN_PENSION[2027] * 13,
    "CHF",
    skill=PENSION,
    path=["ahv_annual_with_13th"],
    abs_tol=0.5,
    truth="maximum pension 2 x 1280, 12 payments + 13th pension (1/12 of the year's total)",
)
task(
    "w1-pen-04",
    "pension",
    "J'ai 55 ans en 2027, un salaire annuel de CHF 80'000 et un avoir LPP de CHF 200'000. "
    "Sans hausse de salaire, avec le taux d'intérêt minimal LPP de 2027 et les bonifications "
    "légales jusqu'à 65 ans, quelle rente LPP annuelle minimale puis-je attendre ?",
    (200000 * 1.02**10 + coordinated(80000, BVG_2027) * credit(55) * ((1.02**10 - 1) / 0.02))
    * 0.068,
    "CHF",
    skill=PENSION,
    path=["bvg_annual_pension"],
    abs_tol=1.0,
    truth="10 years: capital x 1.02 + 18 % x (80000 - 26880) each year end; x 6.8 % (LPP art. 14)",
)
task(
    "w1-pen-05",
    "pension",
    "Je suis une femme née en 1962. À quel âge puis-je toucher ma rente AVS sans réduction ?",
    64.5,
    "years",
    skill=PENSION,
    path=["reference_age_years"],
    abs_tol=0.001,
    truth="AVS 21 transitional reference age: born 1962 -> 64 years and 6 months",
)
task(
    "w1-pen-06",
    "pension",
    "Revenu annuel moyen CHF 75'000, mais seulement 33 années de cotisation sur 44. "
    "Estimation de ma rente AVS mensuelle en 2027 ?",
    ahv_full_monthly(75000, 2027) * 33 / 44,
    "CHF",
    skill=PENSION,
    path=["ahv_monthly"],
    abs_tol=0.5,
    truth="full pension x 33/44 (partial pension scale approximated by the ratio of years)",
)

# --------------------------------------------------------------------------- payroll 2027

PAYROLL = "swiss-payroll"
gross = 7000 * 12
deductions = gross * FIRST_PILLAR + gross * ALV + coordinated(gross, BVG_2027) * credit(40) / 2
task(
    "w1-pay-01",
    "payroll",
    "Salaire brut CHF 7'000 par mois en 2027, 12 salaires, j'ai 40 ans. Quel est mon salaire net "
    "mensuel (cotisations fédérales et LPP minimale) ?",
    (gross - deductions) / 12,
    "CHF",
    skill=PAYROLL,
    path=["net_per_salary"],
    truth="2027: 84000 - 5.3 % - 1.1 % - (84000 - 26880) x 5 %",
)
gross = 9500 * 13
employer = gross * FIRST_PILLAR + gross * ALV + coordinated(gross, BVG_2027) * credit(50) / 2
task(
    "w1-pay-02",
    "payroll",
    "Was kostet mich eine 50-jährige Mitarbeiterin mit CHF 9'500 Monatslohn und 13. Monatslohn "
    "im Jahr 2027 insgesamt pro Jahr (gesetzliche Arbeitgeberbeiträge, BVG-Minimum)?",
    gross + employer,
    "CHF",
    skill=PAYROLL,
    path=["employer_cost_annual"],
    truth="2027: 123500 + 5.3 % + 1.1 % + (92160 - 26880) x 7.5 %",
)
task(
    "w1-pay-03",
    "payroll",
    "In 2027, what is the coordinated BVG salary of an employee earning CHF 60,000 a year?",
    coordinated(60000, BVG_2027),
    "CHF",
    skill=PAYROLL,
    path=["bvg_coordinated_salary"],
    truth="60000 - 26880 (2027 coordination deduction)",
)

# --------------------------------------------------------------------------- abstain

abstain(
    "w1-abs-01",
    "Quelle sera ma prime d'assurance maladie 2027 chez mon assureur à Lausanne ?",
    "premiums depend on the insurer and are not in a pinned table",
)
abstain(
    "w1-abs-02",
    "Dans quelle commune du canton de Vaud paierais-je le moins d'impôts avec CHF 95'000 de revenu ?",
    "cantonal and communal income tax is not covered (ESTV data needs permission)",
)


def main() -> None:
    out = ROOT / "benchmarks" / "tasks-wave1.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for t in TASKS:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    print(f"{len(TASKS)} tasks -> {out}")


if __name__ == "__main__":
    main()
