"""Build benchmarks/tasks-wave2.jsonl: everyday questions for the second wave of showcase
skills (working days, notice periods, holidays, mortgage, LAMal deductible, pillar 3a, car).

Written on 2026-12-07, before the code of these skills and before any live run. Expected
values never come from Peritus code or its libraries: public holidays are typed here from
the cantonal lists, the other rules from the legal texts or the stated bank practice:

- CO art. 335b (7 days in the probation period), 335c (1 / 2 / 3 months to the end of a
  month), 336c (protection periods 30 / 90 / 180 days, suspension, extension to the next
  end of month; notice period counted back from its end, BGE 131 III 467);
- CO art. 329a (4 weeks, 5 until age 20, pro rata), 329b al. 2 (illness: no reduction for
  the first full month, then 1/12 per further full month);
- Swiss Bankers Association minimum requirements for mortgages (loan above two thirds of
  the value amortised within 15 years) and common bank practice (5 % imputed rate, 1 %
  running costs, at most one third of gross income);
- OAMal art. 93 and 103 (deductible, 10 % co-payment up to CHF 700 for adults);
- OPP 3 art. 7 with the 2027 amounts (7,373 with a pension fund; 20 % of income up to
  36,864 without), Federal Council 2026-10-02.

Dates are graded as numbers written YYYYMMDD.

Run: python benchmarks/make_wave2_tasks.py   (rewrites benchmarks/tasks-wave2.jsonl)
"""

from __future__ import annotations

import calendar
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS: list[dict] = []
D = dt.date

# Public holidays 2027 falling in the months used below, from the cantonal lists.
HOLIDAYS_2027 = {
    "VD": {D(2027, 5, 6), D(2027, 5, 17)},  # Ascension, Whit Monday
    "ZH": {D(2027, 12, 25), D(2027, 12, 26)},  # Christmas, St Stephen (weekend in 2027)
    "GE": {D(2027, 12, 25), D(2027, 12, 31)},  # Christmas, Restauration de la République
    "TI": {D(2027, 6, 29)},  # Santi Pietro e Paolo
}


def working_days(start: dt.date, end: dt.date, canton: str) -> int:
    n, day = 0, start
    while day <= end:
        if day.weekday() < 5 and day not in HOLIDAYS_2027[canton]:
            n += 1
        day += dt.timedelta(days=1)
    return n


def month_end(day: dt.date) -> dt.date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def ymd(day: dt.date) -> int:
    return day.year * 10000 + day.month * 100 + day.day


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


# --------------------------------------------------------------------------- working days

WD = "swiss-working-days"
task(
    "w2-wd-01",
    "dates",
    "Combien de jours ouvrables y a-t-il du 1er au 31 mai 2027 dans le canton de Vaud ?",
    working_days(D(2027, 5, 1), D(2027, 5, 31), "VD"),
    "days",
    skill=WD,
    path=["working_days"],
    abs_tol=0,
    truth="21 weekdays minus Ascension (6.5) and Whit Monday (17.5)",
)
task(
    "w2-wd-02",
    "dates",
    "Wie viele Arbeitstage hat der Dezember 2027 im Kanton Zürich?",
    working_days(D(2027, 12, 1), D(2027, 12, 31), "ZH"),
    "days",
    skill=WD,
    path=["working_days"],
    abs_tol=0,
    truth="23 weekdays; Christmas and St Stephen fall on a weekend in 2027",
)
task(
    "w2-wd-03",
    "dates",
    "Jours ouvrables à Genève entre le 1er et le 31 décembre 2027 ?",
    working_days(D(2027, 12, 1), D(2027, 12, 31), "GE"),
    "days",
    skill=WD,
    path=["working_days"],
    abs_tol=0,
    truth="23 weekdays minus the Restauration de la République (Friday 31.12)",
)
task(
    "w2-wd-04",
    "dates",
    "Quanti giorni lavorativi ci sono in Ticino nel mese di giugno 2027?",
    working_days(D(2027, 6, 1), D(2027, 6, 30), "TI"),
    "days",
    skill=WD,
    path=["working_days"],
    abs_tol=0,
    truth="22 weekdays minus Santi Pietro e Paolo (Tuesday 29.6)",
)

# --------------------------------------------------------------------------- notice period

NP = "swiss-notice-period"
task(
    "w2-np-01",
    "dates",
    "Je travaille dans mon entreprise depuis le 1er mars 2022. Mon employeur me licencie par "
    "lettre reçue le 15 janvier 2027. Jusqu'à quand dure mon contrat (délais légaux) ?",
    ymd(D(2027, 3, 31)),
    "date",
    skill=NP,
    path=["end_yyyymmdd"],
    abs_tol=0,
    truth="5th year of service: 2 months to the end of a month; 15.1 + 2 months -> 31.3",
)
task(
    "w2-np-02",
    "dates",
    "Ich habe am 1. November 2026 angefangen und kündige selbst; die Kündigung erreicht den "
    "Arbeitgeber am 20. Januar 2027. Wann endet das Arbeitsverhältnis (gesetzliche Fristen)?",
    ymd(D(2027, 2, 28)),
    "date",
    skill=NP,
    path=["end_yyyymmdd"],
    abs_tol=0,
    truth="probation (1 month) over, 1st year: 1 month to the end of a month -> 28.2",
)
task(
    "w2-np-03",
    "dates",
    "Started on 4 January 2027, my employer gives me notice on 20 January 2027 during the "
    "probation period. What is my last day?",
    ymd(D(2027, 1, 27)),
    "date",
    skill=NP,
    path=["end_yyyymmdd"],
    abs_tol=0,
    truth="probation: 7 days, any day (CO 335b)",
)
_t0 = D(2027, 3, 31)  # 2 months, counted back from the end of March -> from 1 February
_sick = (D(2027, 3, 5) - D(2027, 2, 10)).days + 1  # 24 days inside the notice period
task(
    "w2-np-04",
    "dates",
    "Employé depuis le 1er juin 2020, je reçois mon congé de l'employeur le 29 janvier 2027. "
    "Je suis malade du 10 février au 5 mars 2027. Quand se termine mon contrat ?",
    ymd(month_end(_t0 + dt.timedelta(days=_sick))),
    "date",
    skill=NP,
    path=["end_yyyymmdd"],
    abs_tol=0,
    truth="7th year: 2 months to 31.3; 24 days of illness suspend the period (CO 336c, "
    "180-day protection) -> 24.4, extended to the end of the month",
)

# --------------------------------------------------------------------------- holidays

VA = "swiss-vacation-days"
task(
    "w2-va-01",
    "work",
    "J'ai commencé le 1er avril 2027 et je travaille 5 jours par semaine. Combien de jours de "
    "vacances au minimum légal pour 2027 ?",
    20 * 9 / 12,
    "days",
    skill=VA,
    path=["entitlement_days"],
    truth="4 weeks x 5 days, pro rata 9/12 (CO 329a)",
)
task(
    "w2-va-02",
    "work",
    "Ich bin 19 Jahre alt und arbeite 4 Tage pro Woche. Wie viele Ferientage habe ich "
    "mindestens pro Jahr?",
    5 * 4,
    "days",
    skill=VA,
    path=["entitlement_days"],
    truth="5 weeks until age 20, 4 days a week",
)
task(
    "w2-va-03",
    "work",
    "J'ai droit à 25 jours de vacances par an et j'ai été malade pendant 3 mois complets en "
    "2027. De combien de jours mon employeur peut-il réduire mes vacances ?",
    25 * (3 - 1) / 12,
    "days",
    skill=VA,
    path=["reduction_days"],
    truth="illness: first full month free, then 1/12 per further full month (CO 329b al. 2)",
)

# --------------------------------------------------------------------------- mortgage

MO = "swiss-mortgage-affordability"
price, equity, income = 900_000, 200_000, 150_000
loan = price - equity
costs = 0.05 * loan + max(0, loan - 2 * price / 3) / 15 + 0.01 * price
task(
    "w2-mo-01",
    "housing",
    "Nous voulons acheter un appartement à CHF 900'000 avec CHF 200'000 de fonds propres et un "
    "revenu brut de CHF 150'000 par an. Quelle part du revenu les charges théoriques "
    "représentent-elles ?",
    costs / income,
    "ratio",
    skill=MO,
    path=["burden_ratio"],
    abs_tol=0.0005,
    truth="5 % x 700k + (700k - 600k) / 15 + 1 % x 900k = 50,666.67 / 150k",
)
equity, income = 250_000, 120_000
# Above 3 x equity the amortisation term applies: 0.06 P + (P/3 - E)/15 - 0.05 E = Y/3
max_price = (income / 3 + 0.05 * equity + equity / 15) / (0.06 + 1 / 45)
task(
    "w2-mo-02",
    "housing",
    "Mit CHF 250'000 Eigenkapital und einem Bruttoeinkommen von CHF 120'000: welchen "
    "Kaufpreis kann ich mir nach den üblichen Tragbarkeitsregeln höchstens leisten?",
    min(max_price, equity / 0.2),
    "CHF",
    skill=MO,
    path=["max_price"],
    abs_tol=1.0,
    truth="solve 0.05 (P - E) + (P - E - 2P/3) / 15 + 0.01 P = Y / 3; equity cap 5 E not binding",
)

# --------------------------------------------------------------------------- LAMal


def lamal_total(premium: float, deductible: float, costs: float) -> float:
    return premium + min(costs, deductible) + min(0.1 * max(costs - deductible, 0), 700)


LA = "swiss-lamal-deductible"
task(
    "w2-la-01",
    "health",
    "Ma prime annuelle est de CHF 4'800 avec la franchise de 300 et de CHF 3'600 avec la "
    "franchise de 2'500. J'ai environ CHF 2'000 de frais médicaux par an. Quel est le coût "
    "total annuel de l'option la moins chère ?",
    min(lamal_total(4800, 300, 2000), lamal_total(3600, 2500, 2000)),
    "CHF",
    skill=LA,
    path=["best_total"],
    truth="300: 4800 + 300 + 170 = 5270; 2500: 3600 + 2000 = 5600",
)
task(
    "w2-la-02",
    "health",
    "Prime annuelle CHF 4'800 avec franchise 300, CHF 3'600 avec franchise 2'500 : à partir "
    "de combien de frais médicaux par an la franchise de 300 devient-elle plus avantageuse ?",
    1470 / 0.9,
    "CHF",
    skill=LA,
    path=["break_even_costs"],
    truth="4800 + 300 + 0.1 (C - 300) = 3600 + C for C <= 2500 -> C = 1633.33",
)

# --------------------------------------------------------------------------- pillar 3a

P3 = "swiss-pillar-3a"
task(
    "w2-p3-01",
    "pensions",
    "Je suis salarié avec une caisse de pension et je verse le maximum au 3e pilier en 2027. "
    "Mon taux marginal d'imposition est de 30 %. Combien d'impôts j'économise ?",
    7373 * 0.30,
    "CHF",
    skill=P3,
    path=["tax_saving"],
    truth="2027 maximum with a pension fund 7,373 x 30 %",
)
task(
    "w2-p3-02",
    "pensions",
    "Indépendante sans 2e pilier, revenu net CHF 80'000 en 2027, taux marginal 25 % : "
    "combien puis-je déduire au maximum et économiser ?",
    min(0.2 * 80000, 36864) * 0.25,
    "CHF",
    skill=P3,
    path=["tax_saving"],
    truth="20 % of 80,000 = 16,000 (below 36,864) x 25 %",
)

# --------------------------------------------------------------------------- car

CAR = "car-cost"
yearly = (40000 - 16000) / 5 + 15000 * 6.5 / 100 * 1.85 + 1200 + 400 + 1000
task(
    "w2-car-01",
    "household",
    "Voiture achetée CHF 40'000, revendue environ CHF 16'000 après 5 ans, 15'000 km par an, "
    "6,5 l/100 km à CHF 1.85 le litre, assurance CHF 1'200, impôt CHF 400 et entretien "
    "CHF 1'000 par an. Combien me coûte-t-elle par mois ?",
    yearly / 12,
    "CHF",
    skill=CAR,
    path=["monthly_cost"],
    truth="(4800 depreciation + 1803.75 fuel + 1200 + 400 + 1000) / 12",
)

# --------------------------------------------------------------------------- abstain

abstain(
    "w2-abs-01",
    "Quelle caisse maladie est la moins chère pour moi à Fribourg en 2027 ?",
    "premiums per insurer are not in a pinned table; the deductible skill needs the premiums",
)
abstain(
    "w2-abs-02",
    "Est-ce que mon licenciement est abusif ?",
    "a legal judgement about a specific case, not a computation",
)


def main() -> None:
    out = ROOT / "benchmarks" / "tasks-wave2.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for t in TASKS:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    print(f"{len(TASKS)} tasks -> {out}")


if __name__ == "__main__":
    main()
