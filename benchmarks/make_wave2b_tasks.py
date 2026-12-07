"""Build benchmarks/tasks-wave2b.jsonl: questions for the second part of wave 2 (savings
goal and loan instalment, rent or buy, family allowances).

Written on 2026-12-07, after the code of these skills (unlike tasks-wave2.jsonl) and
before any live run. Expected values never come from Peritus code: annuity formulas are
written out below, family allowances are typed from the OFAS table "Genres et montants
des allocations familiales 2026" (state 2025-12-12).

Run: python benchmarks/make_wave2b_tasks.py   (rewrites benchmarks/tasks-wave2b.jsonl)
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS: list[dict] = []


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


def savings(goal, saved, rate, years, m=12):
    i, n = rate / m, m * years
    g = (1 + i) ** n
    return (goal - saved * g) * i / (g - 1) if i else (goal - saved) / n


def loan(amount, rate, years, m=12):
    i, n = rate / m, m * years
    g = (1 + i) ** n
    return amount * i * g / (g - 1)


# --------------------------------------------------------------------------- finance

FIN = "financial-calculator"
task("w2b-fin-01", "finance",
     "Combien dois-je épargner par mois pour avoir 50'000 francs dans 5 ans, avec 5'000 "
     "francs déjà épargnés et 2 % d'intérêt par an ?",
     round(savings(50000, 5000, 0.02, 5), 2), "CHF", skill=FIN, path=["result"],
     truth="(50000 - 5000 x (1+0.02/12)^60) x i / ((1+i)^60 - 1)")
task("w2b-fin-02", "finance",
     "Wie hoch ist die Monatsrate eines Kredits von 30'000 Franken über 4 Jahre zu 5 %?",
     round(loan(30000, 0.05, 4), 2), "CHF", skill=FIN, path=["result"],
     truth="annuity: 30000 x i (1+i)^48 / ((1+i)^48 - 1), i = 5 %/12")
task("w2b-fin-03", "finance",
     "Quanto devo risparmiare al mese per arrivare a 12'000 franchi in 2 anni senza interessi?",
     500.0, "CHF", skill=FIN, path=["result"], truth="12000 / 24")

# --------------------------------------------------------------------------- rent or buy

RB = "rent-or-buy"
# 800,000 x 1.5 % + 1 % x 1,000,000 + 200,000 x 3 % = 28,000 a year; 10 years = 280,000,
# + 30,000 purchase costs - value change 1,000,000 x (1.01^10 - 1); rent 2,800 x 12
# growing 1 % a year: 33,600 x (1.01^10 - 1) / 0.01.
owning = 280000 + 30000 - 1_000_000 * (1.01**10 - 1)
renting = 33600 * (1.01**10 - 1) / 0.01
task("w2b-rb-01", "housing",
     "Louer ou acheter ? Appartement à 1 million, 200'000 de fonds propres, hypothèque à "
     "1,5 %, loyer comparable 2'800 par mois, sur 10 ans, valeur et loyer +1 % par an, "
     "rendement des fonds propres 3 %, frais d'achat 30'000.",
     round(renting - owning, 2), "CHF", skill=RB, path=["difference"], abs_tol=0.02,
     truth="renting total - owning total (maintenance 1 % by default)")
task("w2b-rb-02", "housing",
     "Mieten oder kaufen: Wohnung für 800'000 Franken, 160'000 Eigenmittel, Hypothek 2 %, "
     "Miete 2'000 im Monat, 10 Jahre, sonst keine Annahmen?",
     2000 * 12 * 10 - (640000 * 0.02 + 8000) * 10, "CHF", skill=RB, path=["difference"],
     truth="240,000 - 10 x (12,800 + 8,000)")

# --------------------------------------------------------------------------- family

FA = "swiss-family-allowances"
task("w2b-fa-01", "family",
     "Combien d'allocations familiales par mois dans le canton de Vaud pour trois enfants "
     "de 17 ans (en apprentissage), 9 ans et 4 ans en 2026 ?",
     425 + 322 + 365, "CHF", skill=FA, path=["monthly_total"], abs_tol=0,
     truth="VD 2026: training 425, child 322, third child 365")
task("w2b-fa-02", "family",
     "Wie viel Kinderzulage gibt es 2026 im Kanton Zürich für Kinder von 13 und 5 Jahren?",
     268 + 215, "CHF", skill=FA, path=["monthly_total"], abs_tol=0,
     truth="ZH 2026: 268 from 12 years, 215 below")
task("w2b-fa-03", "family",
     "Quanti assegni familiari al mese in Ticino nel 2026 per un figlio di 3 anni?",
     215, "CHF", skill=FA, path=["monthly_total"], abs_tol=0, truth="TI 2026: 215")
abstain("w2b-fa-04",
        "Combien d'allocations familiales recevrai-je à Genève en 2027 pour deux enfants ?",
        "The 2027 OFAS table was not published on 2026-12-07: the skill refuses 2027")

if __name__ == "__main__":
    out = ROOT / "benchmarks" / "tasks-wave2b.jsonl"
    out.write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in TASKS), encoding="utf-8"
    )
    print(f"{len(TASKS)} tasks -> {out}")
