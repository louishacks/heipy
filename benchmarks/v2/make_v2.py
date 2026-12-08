"""Build the Peritus benchmark v2: a large task set written before any result.

PRIVATE: this script and the held-out split it writes are kept OUT of the Git repository
until the held-out split has been run and reported. Only the public dev split and the
SHA-256 manifest are committed (benchmarks/v2/).

Rules (docs/benchmark-v2.md):
- Expected values never come from Peritus code. Closed-form formulas, the legal texts
  (constants below, each with its source) and official data downloaded directly from the
  producers (BFS, SNB data portal), never through the MCP servers Peritus uses.
- Every task records `truth` (how the value was obtained) and `sources`.
- Four languages (fr, de, it, en), realistic phrasing, Swiss number formats.
- Expected outcomes: `value`, `clarify` (the request lacks something essential or is
  ambiguous) or `decline` (out of scope, forecast, or a trap).

Run: python make_v2.py <out_dir>   (writes dev.jsonl, heldout.jsonl, all.jsonl)
"""

from __future__ import annotations

import datetime as dt
import json
import math
import random
import statistics
import sys
from fractions import Fraction
from pathlib import Path

R = random.Random(20261208)
TASKS: list[dict] = []
LANGS = ["fr", "de", "it", "en"]
_counter: dict[str, int] = {}


def _id(prefix: str) -> str:
    _counter[prefix] = _counter.get(prefix, 0) + 1
    return f"v2-{prefix}-{_counter[prefix]:02d}"


def add(prefix, skill, lang, query, value, unit, path, *, truth, sources, tol=0.01, rel=None,
        scale=1.0, qa=None, tags=()):
    TASKS.append({
        "id": _id(prefix),
        "category": prefix,
        "lang": lang,
        "expect": "value",
        "tags": list(tags),
        "query": query,
        "expected": {"value": round(float(value), 6), "unit": unit, "abs_tol": tol,
                     "rel_tol": rel},
        "peritus": {"skill": skill, "path": path, "scale": scale},
        "truth": truth,
        "sources": list(sources),
        "qa_inputs": qa,
    })


def abstain(prefix, lang, query, expect, *, truth, tags=(), skill_hint=None):
    assert expect in ("clarify", "decline")
    TASKS.append({
        "id": _id(prefix),
        "category": prefix,
        "lang": lang,
        "expect": expect,
        "tags": list(tags),
        "query": query,
        "expected": {"value": None, "unit": None, "abs_tol": None, "rel_tol": None},
        "peritus": {"skill": None, "path": None, "scale": 1.0},
        "truth": truth,
        "sources": [],
        "skill_hint": skill_hint,  # the skill a router would be tempted by (analysis only)
    })


# --------------------------------------------------------------------------- formatting

_LANG_COUNT = {lang: 0 for lang in LANGS}
_LANG_WEIGHT = {"fr": 0.3, "de": 0.3, "it": 0.2, "en": 0.2}


def lang_cycle(n):
    """n languages chosen so that the whole set stays near 30/30/20/20 % fr/de/it/en."""
    out = []
    for _ in range(n):
        total = sum(_LANG_COUNT.values()) + 1
        lang = min(LANGS, key=lambda lg: (_LANG_COUNT[lg] - _LANG_WEIGHT[lg] * total, R.random()))
        _LANG_COUNT[lang] += 1
        out.append(lang)
    R.shuffle(out)
    return out


def num(x, lang, decimals=None, style=None):
    """Swiss number formats: 12'500.50, 12 500,50, 12'500,50 (realistic mix)."""
    if decimals is None:
        decimals = 0 if float(x).is_integer() else 2
    s = f"{abs(x):,.{decimals}f}"  # 12,500.50
    style = style or R.choice({"fr": ["apo", "space_comma", "apo_comma"],
                               "de": ["apo", "apo", "apo_comma"],
                               "it": ["apo", "apo_comma", "dot_comma"],
                               "en": ["comma", "apo"]}[lang])
    whole, _, frac = s.partition(".")
    if abs(x) < 10000 and R.random() < 0.4:
        whole = whole.replace(",", "")
    sep = {"apo": "'", "space_comma": " ", "apo_comma": "'", "dot_comma": ".",
           "comma": ","}[style]
    dec_sep = "," if style in ("space_comma", "apo_comma", "dot_comma") else "."
    whole = whole.replace(",", sep)
    out = whole + (dec_sep + frac if frac else "")
    return ("-" if x < 0 else "") + out


def chf(x, lang, decimals=None):
    n = num(x, lang, decimals)
    form = R.choice({"fr": ["CHF {}", "{} francs", "{} CHF", "Fr. {}"],
                     "de": ["CHF {}", "Fr. {}", "{} Franken", "CHF {}"],
                     "it": ["CHF {}", "{} franchi", "fr. {}"],
                     "en": ["CHF {}", "CHF {}", "{} francs"]}[lang])
    return form.format(n)


def pct(x, lang):
    """x in percent units (2.5 -> '2.5 %')."""
    s = f"{x:g}"
    if lang != "en":
        s = s.replace(".", ",")
    return s + R.choice([" %", "%"] if lang != "en" else ["%", " %", " percent"])


MONTHS = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
           "septembre", "octobre", "novembre", "décembre"],
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
           "September", "Oktober", "November", "Dezember"],
    "it": ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
           "settembre", "ottobre", "novembre", "dicembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
}


def date(d: dt.date, lang, numeric=None):
    if numeric is None:
        numeric = R.random() < 0.3
    if numeric:
        return d.strftime("%d.%m.%Y") if lang != "en" else d.strftime("%d/%m/%Y")
    m = MONTHS[lang][d.month - 1]
    if lang == "fr":
        return f"{'1er' if d.day == 1 else d.day} {m} {d.year}"
    if lang == "de":
        return f"{d.day}. {m} {d.year}"
    if lang == "it":
        return f"{'1°' if d.day == 1 else d.day} {m} {d.year}"
    return f"{d.day} {m} {d.year}"


def month_year(month, year, lang):
    return f"{MONTHS[lang][month - 1]} {year}"


def pick(templates: dict, lang):
    return R.choice(templates[lang])


def ymd(d: dt.date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


# =========================================================================== finance
FIN = "financial-calculator"
SRC_FIN = ["closed-form time-value-of-money formulas (any corporate finance textbook)"]


def gen_finance():
    # compound interest
    T = {
        "fr": ["J'ai {P} sur un compte à {r} par an, intérêts capitalisés {freq}. Combien aurai-je après {n} ans ?",
               "Si je place {P} à {r} l'an pendant {n} ans (capitalisation {freq}), quelle somme j'obtiens au bout ?"],
        "de": ["Ich lege {P} zu {r} Zins pro Jahr an, Zinseszins {freq}. Wie viel habe ich nach {n} Jahren?",
               "Was wird aus {P} nach {n} Jahren bei {r} Jahreszins ({freq} verzinst)?"],
        "it": ["Ho {P} su un conto al {r} annuo, interessi capitalizzati {freq}. Quanto avrò dopo {n} anni?"],
        "en": ["I put {P} in a savings account paying {r} a year, compounded {freq}. How much will I have after {n} years?"],
    }
    FREQ = {1: {"fr": "annuellement", "de": "jährlich", "it": "annualmente", "en": "annually"},
            4: {"fr": "chaque trimestre", "de": "vierteljährlich", "it": "trimestralmente", "en": "quarterly"},
            12: {"fr": "mensuellement", "de": "monatlich", "it": "mensilmente", "en": "monthly"}}
    for lang in lang_cycle(5):
        P = R.choice([5000, 8000, 12500, 20000, 35000, 50000, 75000])
        r = R.choice([0.8, 1.25, 1.5, 2, 2.25, 3, 3.5, 4.2])
        n = R.choice([3, 5, 7, 10, 15, 20])
        m = R.choice([1, 1, 4, 12])
        v = P * (1 + r / 100 / m) ** (m * n)
        q = pick(T, lang).format(P=chf(P, lang), r=pct(r, lang), n=n, freq=FREQ[m][lang])
        add("fin", FIN, lang, q, v, "CHF", ["result"], tol=0.5, truth=f"{P} (1 + {r}%/{m})^({m}x{n})",
            sources=SRC_FIN, qa={"operation": "compound_interest", "principal": P,
                                  "annual_rate": r / 100, "years": n, "compounding_per_year": m})
    # present value
    T = {
        "fr": ["Combien dois-je placer aujourd'hui à {r} par an (intérêts composés annuels) pour avoir {F} dans {n} ans ?",
               "Pour disposer de {F} dans {n} ans, quel capital faut-il investir maintenant à un rendement de {r} par an ?"],
        "de": ["Wie viel muss ich heute zu {r} pro Jahr (jährlicher Zinseszins) anlegen, um in {n} Jahren {F} zu haben?"],
        "it": ["Quanto devo investire oggi al {r} annuo (interesse composto annuale) per avere {F} fra {n} anni?"],
        "en": ["What is the present value of {F} received in {n} years, discounted at {r} a year?",
               "How much do I need to invest today at {r} per year, compounded annually, to reach {F} in {n} years?"],
    }
    for lang in lang_cycle(5):
        F = R.choice([20000, 30000, 50000, 80000, 100000, 150000])
        r = R.choice([1.5, 2, 2.5, 3, 4, 5])
        n = R.choice([4, 6, 8, 10, 12, 18])
        v = F / (1 + r / 100) ** n
        q = pick(T, lang).format(F=chf(F, lang), r=pct(r, lang), n=n)
        add("fin", FIN, lang, q, v, "CHF", ["result"], tol=0.5, truth=f"{F} / (1 + {r}%)^{n}",
            sources=SRC_FIN, qa={"operation": "present_value", "future_value": F,
                                  "annual_rate": r / 100, "years": n})
    # future value of savings plan
    T = {
        "fr": ["Je mets de côté {A} à la fin de chaque mois pendant {n} ans, rémunéré à {r} par an (capitalisation mensuelle). Quel capital à la fin ?",
               "Épargne : {A} versés chaque fin de mois, {n} ans, taux {r} l'an, capitalisation mensuelle. Montant final ?"],
        "de": ["Ich spare {A} am Ende jedes Monats während {n} Jahren zu {r} Jahreszins (monatliche Verzinsung). Welches Endkapital ergibt sich?"],
        "it": ["Verso {A} alla fine di ogni mese per {n} anni a un tasso del {r} annuo con capitalizzazione mensile. Quanto avrò alla fine?"],
        "en": ["If I save {A} at the end of every month for {n} years at {r} a year, compounded monthly, how much will I have?"],
    }
    for lang in lang_cycle(5):
        A = R.choice([100, 150, 200, 300, 500, 750])
        r = R.choice([1, 2, 2.5, 3, 4])
        n = R.choice([5, 10, 15, 20, 25])
        i = r / 100 / 12
        v = A * ((1 + i) ** (12 * n) - 1) / i
        q = pick(T, lang).format(A=chf(A, lang), r=pct(r, lang), n=n)
        add("fin", FIN, lang, q, v, "CHF", ["result"], tol=1.0,
            truth=f"{A} ((1+i)^{12*n} - 1)/i, i = {r}%/12", sources=SRC_FIN,
            qa={"operation": "future_value", "annual_rate": r / 100, "years": n,
                "periodic_payment": A, "payments_per_year": 12})
    # growth rate
    T = {
        "fr": ["Notre chiffre d'affaires est passé de {S} à {E} en {n} ans. Quel est le taux de croissance annuel moyen, en % ?",
               "Le prix est passé de {S} à {E} en {n} ans : quelle croissance annuelle moyenne (en pourcent) ?"],
        "de": ["Der Umsatz stieg in {n} Jahren von {S} auf {E}. Wie hoch ist das durchschnittliche jährliche Wachstum in Prozent?"],
        "it": ["Il fatturato è passato da {S} a {E} in {n} anni. Qual è il tasso di crescita annuo medio in percentuale?"],
        "en": ["Revenue went from {S} to {E} over {n} years. What is the compound annual growth rate in percent?"],
    }
    for lang in lang_cycle(5):
        S = R.choice([180000, 250000, 400000, 1200000, 2500000])
        E = round(S * R.uniform(1.1, 1.9), -3)
        n = R.choice([3, 4, 5, 6, 8])
        v = ((E / S) ** (1 / n) - 1) * 100
        q = pick(T, lang).format(S=chf(S, lang), E=chf(E, lang), n=n)
        add("fin", FIN, lang, q, v, "percent", ["result"], tol=0.01, scale=100,
            truth=f"({E}/{S})^(1/{n}) - 1", sources=SRC_FIN,
            qa={"operation": "growth_rate", "start_value": S, "end_value": E, "years": n})
    # inflation adjustment
    T = {
        "fr": ["Avec une inflation de {r} par an, que vaudront {A} d'aujourd'hui en pouvoir d'achat dans {n} ans ?"],
        "de": ["Bei {r} Inflation pro Jahr: wie viel Kaufkraft haben {A} von heute in {n} Jahren noch (in heutigen Franken)?"],
        "it": ["Con un'inflazione del {r} all'anno, quanto varranno in potere d'acquisto {A} di oggi fra {n} anni?"],
        "en": ["With inflation at {r} a year, what will {A} be worth in today's money in {n} years?"],
    }
    for lang in lang_cycle(5):
        A = R.choice([1000, 5000, 10000, 50000, 100000])
        r = R.choice([0.5, 1, 1.5, 2, 3])
        n = R.choice([5, 10, 15, 20])
        v = A / (1 + r / 100) ** n
        q = pick(T, lang).format(A=chf(A, lang), r=pct(r, lang), n=n)
        add("fin", FIN, lang, q, v, "CHF", ["result"], tol=0.5, truth=f"{A} / (1 + {r}%)^{n}",
            sources=SRC_FIN, qa={"operation": "inflation_adjustment", "amount": A,
                                  "annual_inflation_rate": r / 100, "years": n,
                                  "direction": "purchasing_power"})
    # loan payment
    T = {
        "fr": ["J'emprunte {P} à {r} par an sur {n} ans, remboursé par mensualités constantes. Quelle est la mensualité ?",
               "Crédit de {P}, taux annuel {r}, durée {n} ans, mensualités fixes : combien par mois ?"],
        "de": ["Ich nehme einen Kredit von {P} zu {r} Zins auf {n} Jahre, mit gleichbleibenden Monatsraten. Wie hoch ist die Monatsrate?"],
        "it": ["Prendo un prestito di {P} al {r} annuo per {n} anni con rate mensili costanti. Quanto pago al mese?"],
        "en": ["What is the monthly payment on a {P} loan at {r} a year over {n} years (fixed monthly instalments)?"],
    }
    for lang in lang_cycle(5):
        P = R.choice([15000, 25000, 40000, 60000])
        r = R.choice([3.9, 4.9, 5.9, 6.5, 7.9])
        n = R.choice([2, 3, 4, 5])
        i = r / 100 / 12
        N = 12 * n
        v = P * i / (1 - (1 + i) ** -N)
        q = pick(T, lang).format(P=chf(P, lang), r=pct(r, lang), n=n)
        add("fin", FIN, lang, q, v, "CHF", ["result"], tol=0.05,
            truth=f"{P} i / (1 - (1+i)^-{N}), i = {r}%/12", sources=SRC_FIN,
            qa={"operation": "payment", "purpose": "loan_repayment", "present_value": P,
                "annual_rate": r / 100, "years": n, "payments_per_year": 12})


# =========================================================================== calculator
CALC = "exact-calculator"


CALC_FORMULAS = {
    "{a} + {b} - {c}": lambda a, b, c: a + b - c,
    "({a} + {b}) * {c}": lambda a, b, c: (a + b) * c,
    "{a} / {c} + {b}": lambda a, b, c: a / c + b,
    "{a} * {c} - {b}": lambda a, b, c: a * c - b,
    "({a} - {b}) / {c}": lambda a, b, c: (a - b) / c,
    "{a} * {c} / 100": lambda a, b, c: a * c / 100,
    "{a} + {b} + {c}": lambda a, b, c: a + b + c,
    "{a} - {a} * {c} / 100": lambda a, b, c: a - a * c / 100,
    "{a} / {c}": lambda a, b, c: a / c,
    "({a} + {b}) / {c}": lambda a, b, c: (a + b) / c,
    "({a} - {b}) * {c}": lambda a, b, c: (a - b) * c,
}


def gen_calc():
    items = [
        ("fr", "Combien font {a} plus {b} moins {c} ?", "{a} + {b} - {c}"),
        ("de", "Rechne genau: ({a} + {b}) × {c}", "({a} + {b}) * {c}"),
        ("it", "Quanto fa {a} diviso {c}, più {b}?", "{a} / {c} + {b}"),
        ("en", "Exactly what is {a} × {c} − {b}?", "{a} * {c} - {b}"),
        ("fr", "Calcule ({a} − {b}) ÷ {c}, au centime près.", "({a} - {b}) / {c}"),
        ("de", "Wie viel sind {c} % von {a}?", "{a} * {c} / 100"),
        ("it", "Somma esatta: {a} + {b} + {c}", "{a} + {b} + {c}"),
        ("en", "What's {a} minus {c} percent of it?", "{a} - {a} * {c} / 100"),
        ("fr", "J'ai trois factures : {a}, {b} et {c}. Total ?", "{a} + {b} + {c}"),
        ("de", "Drei Rechnungen über {a}, {b} und {c} – wie viel macht das zusammen?", "{a} + {b} + {c}"),
        ("fr", "{a} réparti en {c} parts égales, ça fait combien par part ?", "{a} / {c}"),
        ("en", "Split a bill of {a} between {c} people plus a tip of {b} in total: how much each?", "({a} + {b}) / {c}"),
        ("it", "Quanto fa ({a} − {b}) × {c}?", "({a} - {b}) * {c}"),
        ("de", "Was ergibt {a} geteilt durch {c}?", "{a} / {c}"),
    ]
    for lang, tpl, expr in items:
        _LANG_COUNT[lang] += 1
        a = Fraction(R.randint(10000, 999999), 100)
        b = Fraction(R.randint(100, 50000), 100)
        c = R.choice([3, 4, 6, 7, 8, 12, 15, 24])
        v = CALC_FORMULAS[expr](a, b, Fraction(c))
        fmt = lambda x: num(float(x), lang, 2)
        q = tpl.format(a=fmt(a), b=fmt(b), c=c)
        plain = expr.format(a=f"{float(a):.2f}", b=f"{float(b):.2f}", c=c)
        add("calc", CALC, lang, q, float(v), "number", ["result"], tol=0.005,
            truth=f"exact rational arithmetic: {plain}", sources=["arithmetic (Python fractions)"],
            qa={"expression": plain})


# =========================================================================== statistics
STATS = "statistical-analysis"
SRC_STATS = ["textbook definitions (sample variance with n - 1, Pearson r, OLS slope)"]


def gen_stats():
    def values(n, lo, hi, d=0):
        return [round(R.uniform(lo, hi), d) if d else R.randint(lo, hi) for _ in range(n)]

    def show(xs, lang):
        return ", ".join(str(x) for x in xs)

    # describe: mean / median / std
    Q = {
        "mean": {"fr": "Voici les ventes journalières de la semaine : {v}. Quelle est la moyenne ?",
                 "de": "Unsere Lieferzeiten in Tagen: {v}. Wie hoch ist der Durchschnitt?",
                 "it": "Tempi di attesa (minuti): {v}. Qual è la media?",
                 "en": "Monthly orders were {v}. What's the average?"},
        "median": {"fr": "Loyers relevés dans l'immeuble : {v}. Quelle est la médiane ?",
                   "de": "Gemessene Werte: {v}. Was ist der Median?",
                   "it": "Stipendi del team (in migliaia): {v}. Qual è la mediana?",
                   "en": "Response times in ms: {v}. What's the median?"},
        "std": {"fr": "Écart-type (échantillon, n − 1) de ces mesures : {v} ?",
                "de": "Wie gross ist die Stichproben-Standardabweichung von {v}?",
                "it": "Deviazione standard campionaria di {v}?",
                "en": "What is the sample standard deviation of {v}?"},
    }
    for stat, f in (("mean", statistics.mean), ("median", statistics.median),
                    ("std", statistics.stdev)):
        for lang in lang_cycle(3):
            xs = values(R.choice([6, 7, 8, 9, 10]), 20, 95)
            v = f(xs)
            add("stats", STATS, lang, Q[stat][lang].format(v=show(xs, lang)), v, "number",
                ["statistics", stat], tol=0.001, truth=f"{stat} of the values",
                sources=SRC_STATS, qa={"operation": "describe", "values": xs})
    # correlation
    Q = {"fr": "Corrélation de Pearson entre la température {x} et les ventes de glaces {y} ?",
         "de": "Pearson-Korrelation zwischen x = {x} und y = {y}?",
         "it": "Qual è il coefficiente di correlazione di Pearson tra x = {x} e y = {y}?",
         "en": "Pearson correlation between ad spend {x} and sales {y}?"}
    for lang in lang_cycle(3):
        n = R.choice([6, 7, 8])
        xs = values(n, 10, 30)
        ys = [round(2 * x + R.uniform(-8, 8), 1) for x in xs]
        v = statistics.correlation(xs, ys)
        q = Q[lang].format(x="[" + ", ".join(map(str, xs)) + "]",
                           y="[" + ", ".join(map(str, ys)) + "]")
        add("stats", STATS, lang, q, v, "number", ["statistics", "r"], tol=0.001,
            truth="Pearson r", sources=SRC_STATS,
            qa={"operation": "correlation", "x": xs, "y": ys, "method": "pearson"})
    # regression slope
    Q = {"fr": "Pente de la régression linéaire de y = {y} sur x = {x} ?",
         "de": "Steigung der linearen Regression von y = {y} auf x = {x}?",
         "it": "Pendenza della retta di regressione di y = {y} su x = {x}?",
         "en": "Slope of the least-squares line of y = {y} on x = {x}?"}
    for lang in lang_cycle(2):
        xs = list(range(1, R.choice([6, 7, 8]) + 1))
        ys = [round(3 * x + 5 + R.uniform(-2, 2), 1) for x in xs]
        v = statistics.linear_regression(xs, ys).slope
        q = Q[lang].format(x="[" + ", ".join(map(str, xs)) + "]",
                           y="[" + ", ".join(map(str, ys)) + "]")
        add("stats", STATS, lang, q, v, "number", ["statistics", "slope"], tol=0.001,
            truth="OLS slope", sources=SRC_STATS,
            qa={"operation": "regression", "x": xs, "y": ys})


# =========================================================================== SME / household
def gen_business():
    # break-even
    S = ["break-even = fixed costs / (price - variable cost per unit)"]
    T = {"fr": ["Mes frais fixes sont de {F} par an. Je vends mon produit {p} pièce et il me coûte {v} à produire. Combien d'unités dois-je vendre au minimum pour couvrir mes frais ?",
                "Seuil de rentabilité : coûts fixes {F}, prix de vente {p}, coût variable {v} par unité. Combien d'unités (arrondi à l'unité supérieure) ?"],
         "de": ["Fixkosten {F} pro Jahr, Verkaufspreis {p}, variable Kosten {v} pro Stück. Wie viele Stück muss ich mindestens verkaufen, um die Gewinnschwelle zu erreichen?"],
         "it": ["Costi fissi {F} all'anno, prezzo di vendita {p}, costo variabile {v} al pezzo. Quanti pezzi devo vendere almeno per andare in pareggio?"],
         "en": ["Fixed costs are {F} a year, I sell at {p} per unit and each unit costs {v}. How many units do I need to sell to break even (rounded up)?"]}
    for lang in lang_cycle(8):
        F = R.choice([24000, 48000, 60000, 85000, 120000, 150000])
        p = R.choice([25, 39, 49.5, 80, 120, 249])
        v = round(p * R.uniform(0.3, 0.7), 1)
        units = math.ceil(Fraction(F) / (Fraction(str(p)) - Fraction(str(v))))
        q = pick(T, lang).format(F=chf(F, lang), p=chf(p, lang), v=chf(v, lang))
        add("biz", "break-even", lang, q, units, "units", ["break_even_units_rounded_up"],
            tol=0, truth=f"ceil({F} / ({p} - {v}))", sources=S,
            qa={"fixed_costs": F, "price": p, "variable_cost": v})
    # car cost
    T = {"fr": ["Voiture achetée {P}, revendue environ {Rv} après {n} ans. Je roule {km} km par an, {c} l/100 km, l'essence à {e} le litre. Assurance {ins}, impôt {tax} et entretien {mt} par an. Combien me coûte-t-elle par mois ?"],
         "de": ["Auto für {P} gekauft, nach {n} Jahren für ca. {Rv} verkauft. {km} km pro Jahr, Verbrauch {c} l/100 km, Benzin {e} pro Liter, Versicherung {ins}, Steuer {tax}, Unterhalt {mt} pro Jahr. Was kostet mich das Auto pro Monat?"],
         "it": ["Auto comprata a {P}, rivenduta a circa {Rv} dopo {n} anni, {km} km all'anno, {c} l/100 km, benzina a {e} al litro, assicurazione {ins}, imposta {tax} e manutenzione {mt} all'anno. Quanto mi costa al mese?"],
         "en": ["Car bought for {P}, resold for about {Rv} after {n} years, {km} km a year at {c} l/100 km, fuel {e} per litre, insurance {ins}, road tax {tax} and servicing {mt} a year. What does it cost me per month?"]}
    for lang in lang_cycle(8):
        P = R.choice([22000, 30000, 38000, 45000, 60000])
        n = R.choice([4, 5, 6, 8])
        Rv = round(P * R.uniform(0.2, 0.45), -3)
        km = R.choice([8000, 12000, 15000, 20000])
        c = R.choice([5.2, 6.0, 6.8, 7.5])
        e = R.choice([1.75, 1.82, 1.89, 1.95])
        ins, tax, mt = R.choice([900, 1100, 1400]), R.choice([250, 380, 520]), R.choice([600, 900, 1200])
        yearly = (P - Rv) / n + km * c / 100 * e + ins + tax + mt
        q = pick(T, lang).format(P=chf(P, lang), Rv=chf(Rv, lang), n=n, km=num(km, lang),
                                 c=num(c, lang, 1), e=chf(e, lang, 2), ins=chf(ins, lang),
                                 tax=chf(tax, lang), mt=chf(mt, lang))
        add("biz", "car-cost", lang, q, yearly / 12, "CHF", ["monthly_cost"], tol=0.05,
            truth="((price - resale)/years + km x l/100 x price per litre + fixed) / 12",
            sources=["straight-line depreciation plus running costs (TCS cost method)"],
            qa={"purchase_price": P, "resale_value": Rv, "years": n, "km_per_year": km,
                "consumption_per_100km": c, "energy_price": e, "insurance_per_year": ins,
                "tax_per_year": tax, "maintenance_per_year": mt})
    # cash flow
    T = {"fr": "Plan de trésorerie sur 12 mois à partir de janvier 2027 : solde de départ {B}. Encaissements {I} par mois. Salaires {S} par mois, loyer {L} par mois, TVA {V} par trimestre (premier paiement en mars). Quel sera le solde à la fin des 12 mois ?",
         "de": "Liquiditätsplan für 12 Monate ab Januar 2027: Anfangsbestand {B}, Einnahmen {I} pro Monat, Löhne {S} pro Monat, Miete {L} pro Monat, MWST {V} pro Quartal (erste Zahlung im März). Wie hoch ist der Kontostand nach 12 Monaten?",
         "it": "Piano di liquidità di 12 mesi da gennaio 2027: saldo iniziale {B}, incassi {I} al mese, salari {S} al mese, affitto {L} al mese, IVA {V} ogni trimestre (primo pagamento a marzo). Quale sarà il saldo alla fine dei 12 mesi?",
         "en": "12-month cash plan from January 2027: opening balance {B}, receipts of {I} a month, salaries {S} a month, rent {L} a month and VAT of {V} every quarter (first in March). What is the closing balance after 12 months?"}
    for lang in lang_cycle(6):
        B = R.choice([20000, 35000, 50000, 80000])
        I = R.choice([42000, 55000, 68000])
        S_ = round(I * R.uniform(0.5, 0.7), -2)
        L = R.choice([3500, 4200, 6000])
        V = R.choice([6000, 9000, 12000])
        close = B + 12 * I - 12 * S_ - 12 * L - 4 * V
        q = T[lang].format(B=chf(B, lang), I=chf(I, lang), S=chf(S_, lang), L=chf(L, lang),
                           V=chf(V, lang))
        add("biz", "cash-flow-forecast", lang, q, close, "CHF", ["closing_balance"], tol=0.01,
            truth="opening + 12 receipts - 12 salaries - 12 rents - 4 VAT payments (Mar, Jun, Sep, Dec)",
            sources=["arithmetic"],
            qa={"start": "2027-01-01", "opening_balance": B, "items": [
                {"label": "receipts", "amount": I, "direction": "in"},
                {"label": "salaries", "amount": S_, "direction": "out"},
                {"label": "rent", "amount": L, "direction": "out"},
                {"label": "VAT", "amount": V, "direction": "out", "first_month": 3,
                 "every_months": 3}]})
    # depreciation (ESTV Merkblatt A 1995, normal rates for the direct federal tax)
    ESTV = {  # category: (declining rate, label per language)
        "production_machines": (0.30, {"fr": "une machine de production", "de": "eine Produktionsmaschine", "it": "una macchina di produzione", "en": "a production machine"}),
        "motor_vehicles": (0.40, {"fr": "un véhicule de livraison", "de": "einen Lieferwagen", "it": "un furgone", "en": "a delivery van"}),
        "furniture_fixtures": (0.25, {"fr": "du mobilier de bureau", "de": "Büromobiliar", "it": "mobili per l'ufficio", "en": "office furniture"}),
        "it_hardware_software": (0.40, {"fr": "des ordinateurs et logiciels", "de": "Computer und Software", "it": "computer e software", "en": "computers and software"}),
        "tools_equipment": (0.45, {"fr": "de l'outillage", "de": "Werkzeuge", "it": "attrezzi", "en": "tools"}),
    }
    SRC_DEP = ["ESTV, Merkblatt A 1995 – Abschreibungen auf dem Anlagevermögen geschäftlicher Betriebe (normal rates; straight-line = half the declining rate)"]
    T = {"fr": ["J'ai acheté {what} pour {C}. Avec le taux normal de l'AFC en dégressif, quelle est la valeur comptable après {n} ans ?"],
         "de": ["Ich habe {what} für {C} gekauft. Wie hoch ist der Buchwert nach {n} Jahren mit dem degressiven Normalsatz der ESTV?"],
         "it": ["Ho comprato {what} per {C}. Con l'aliquota normale AFC degressiva, qual è il valore contabile dopo {n} anni?"],
         "en": ["I bought {what} for {C}. Using the ESTV normal declining-balance rate, what is the book value after {n} years?"]}
    for lang in lang_cycle(8):
        cat = R.choice(list(ESTV))
        rate, labels = ESTV[cat]
        C = R.choice([12000, 25000, 48000, 80000, 150000])
        n = R.choice([1, 2, 3, 4, 5])
        bv = C * (1 - rate) ** n
        q = pick(T, lang).format(what=labels[lang], C=chf(C, lang), n=n)
        add("biz", "swiss-depreciation", lang, q, bv, "CHF", ["book_value_end"], tol=0.05,
            truth=f"{C} x (1 - {rate})^{n}", sources=SRC_DEP,
            qa={"cost": C, "category": cat, "method": "declining", "years": n})
    # late interest (CO 104: 5 %)
    T = {"fr": ["Mon client devait payer une facture de {A} le {due}. Il a finalement payé le {paid}. Combien d'intérêts moratoires au taux légal puis-je lui réclamer ?"],
         "de": ["Eine Rechnung über {A} war am {due} fällig und wurde erst am {paid} bezahlt. Wie viel Verzugszins zum gesetzlichen Satz kann ich verlangen?"],
         "it": ["Una fattura di {A} scadeva il {due} ed è stata pagata il {paid}. Quanti interessi di mora al tasso legale posso chiedere?"],
         "en": ["An invoice of {A} was due on {due} and paid on {paid}. How much default interest at the statutory rate can I claim?"]}
    for lang in lang_cycle(8):
        A = R.choice([2400, 5800, 12500, 18000, 45000])
        due = dt.date(2026, R.randint(1, 8), R.randint(1, 28))
        paid = due + dt.timedelta(days=R.randint(25, 200))
        days = (paid - due).days
        v = A * 0.05 * days / 365
        q = pick(T, lang).format(A=chf(A, lang), due=date(due, lang), paid=date(paid, lang))
        add("biz", "swiss-late-interest", lang, q, v, "CHF", ["interest"], tol=0.05,
            truth=f"{A} x 5 % x {days}/365 (interest from the day after the due date to the payment day)",
            sources=["CO art. 104 al. 1 (5 % a year)", "CO art. 102 al. 2 (default from the agreed due date)"],
            qa={"amount": A, "start": (due + dt.timedelta(days=1)).isoformat(),
                "end": paid.isoformat()})
    # audit requirement (CO 727)
    T = {"fr": "Notre SA avait l'an passé un total du bilan de {b1} millions, un chiffre d'affaires de {r1} millions et {e1} emplois à plein temps ; cette année {b2} millions, {r2} millions et {e2} EPT. Quel type de révision est obligatoire ?",
         "de": "Unsere AG: Vorjahr Bilanzsumme {b1} Mio., Umsatz {r1} Mio., {e1} Vollzeitstellen; letztes Jahr {b2} Mio., {r2} Mio., {e2} Vollzeitstellen. Welche Revision ist vorgeschrieben?",
         "it": "La nostra SA: anno precedente totale di bilancio {b1} milioni, cifra d'affari {r1} milioni, {e1} posti a tempo pieno; ultimo anno {b2} milioni, {r2} milioni, {e2} posti. Quale revisione è obbligatoria?",
         "en": "Our company: previous year balance sheet total CHF {b1} million, revenue CHF {r1} million, {e1} full-time jobs; last year {b2} million, {r2} million and {e2} FTE. Which audit is required?"}
    cases = [(25, 45, 180, 22, 48, 210), (12, 30, 120, 14, 33, 130), (22, 35, 260, 24, 38, 270),
             (5, 8, 6, 6, 9, 8), (30, 20, 100, 31, 25, 120), (18, 42, 300, 25, 39, 240)]
    for lang, (b1, r1, e1, b2, r2, e2) in zip(lang_cycle(len(cases)), cases):
        def over(b, r, e):
            return (b > 20) + (r > 40) + (e > 250)
        if over(b1, r1, e1) >= 2 and over(b2, r2, e2) >= 2:
            v, label = 1, "ordinary"
        elif e2 <= 10:
            v, label = 3, "limited, opting out possible"
        else:
            v, label = 2, "limited"
        q = T[lang].format(b1=b1, r1=r1, e1=e1, b2=b2, r2=r2, e2=e2)
        add("biz", "swiss-audit-requirement", lang, q, v, "code (1 ordinary, 2 limited, 3 opting out)",
            ["result"], tol=0,
            truth=f"CO 727: 2 of 3 thresholds (20 M, 40 M, 250 FTE) in two successive years -> {label}",
            sources=["CO art. 727 al. 1 ch. 2", "CO art. 727a al. 2 (opting out up to 10 FTE)"],
            qa={"previous_year": {"balance_sheet_total": b1 * 1e6, "revenue": r1 * 1e6, "full_time_jobs": e1},
                "last_year": {"balance_sheet_total": b2 * 1e6, "revenue": r2 * 1e6, "full_time_jobs": e2}})


# =========================================================================== Swiss rules
# VAT (LTVA art. 25; rates since 2024-01-01, Federal Decree of 2022 AVS 21; 2018-2023 rates)
VAT = {"new": {"normal": 0.081, "reduced": 0.026, "accommodation": 0.038},
       "old": {"normal": 0.077, "reduced": 0.025, "accommodation": 0.037}}
SRC_VAT = ["LTVA art. 25 (SR 641.20), rates 8.1 / 2.6 / 3.8 % since 2024-01-01, 7.7 / 2.5 / 3.7 % in 2018-2023"]
GOODS = {  # item per language, category
    "normal": [{"fr": "une prestation de conseil", "de": "eine Beratungsleistung", "it": "una consulenza", "en": "consulting work"},
               {"fr": "un repas au restaurant", "de": "ein Essen im Restaurant", "it": "una cena al ristorante", "en": "a restaurant meal"},
               {"fr": "un vélo", "de": "ein Velo", "it": "una bicicletta", "en": "a bicycle"},
               {"fr": "une réparation de voiture", "de": "eine Autoreparatur", "it": "una riparazione dell'auto", "en": "a car repair"}],
    "reduced": [{"fr": "des livres", "de": "Bücher", "it": "dei libri", "en": "books"},
                {"fr": "des produits alimentaires (épicerie)", "de": "Lebensmittel im Laden", "it": "generi alimentari al negozio", "en": "groceries"},
                {"fr": "des médicaments", "de": "Medikamente", "it": "dei medicinali", "en": "medicines"},
                {"fr": "des journaux", "de": "Zeitungen", "it": "dei giornali", "en": "newspapers"}],
    "accommodation": [{"fr": "des nuitées d'hôtel avec petit-déjeuner", "de": "Hotelübernachtungen mit Frühstück", "it": "pernottamenti in albergo con colazione", "en": "hotel nights with breakfast"}],
}


def gen_vat():
    T_add = {"fr": ["Je facture {what} pour {A} hors TVA, le {d}. Quel est le montant TTC ?",
                    "Prix HT {A} pour {what}, vendu le {d} : combien TVA comprise ?"],
             "de": ["Ich verrechne {what} für {A} exkl. MWST am {d}. Wie hoch ist der Betrag inkl. MWST?"],
             "it": ["Fatturo {what} per {A} IVA esclusa il {d}. Qual è l'importo IVA inclusa?"],
             "en": ["I invoice {what} at {A} excluding VAT on {d}. What is the amount including VAT?"]}
    T_ext = {"fr": ["Combien de TVA y a-t-il dans un ticket de {A} TTC pour {what} (le {d}) ?"],
             "de": ["Wie viel MWST ist in einer Rechnung von {A} inkl. MWST für {what} vom {d} enthalten?"],
             "it": ["Quanta IVA è contenuta in uno scontrino di {A} IVA inclusa per {what} del {d}?"],
             "en": ["How much VAT is included in a receipt of {A} (VAT included) for {what}, dated {d}?"]}
    for i, lang in enumerate(lang_cycle(28)):
        cat = R.choice(["normal"] * 3 + ["reduced"] * 2 + ["accommodation"])
        what = R.choice(GOODS[cat])[lang]
        era = "old" if R.random() < 0.2 else "new"
        d = (dt.date(R.choice([2019, 2021, 2023]), R.randint(1, 12), R.randint(1, 28)) if era == "old"
             else dt.date(R.choice([2024, 2025, 2026]), R.randint(1, 12), R.randint(1, 28)))
        rate = VAT[era][cat]
        A = round(R.uniform(40, 9000), R.choice([0, 2]))
        if i % 2 == 0:
            v = A * (1 + rate)
            q = pick(T_add, lang).format(what=what, A=chf(A, lang), d=date(d, lang))
            add("vat", "swiss-vat", lang, q, v, "CHF", ["result"], tol=0.05,
                truth=f"{A} x (1 + {rate}) ({cat} rate on {d})", sources=SRC_VAT,
                qa={"operation": "add_vat", "amount": A, "category": cat, "date": d.isoformat()})
        else:
            v = A * rate / (1 + rate)
            q = pick(T_ext, lang).format(what=what, A=chf(A, lang), d=date(d, lang))
            add("vat", "swiss-vat", lang, q, v, "CHF", ["details", "vat"], tol=0.05,
                truth=f"{A} x {rate}/(1 + {rate}) ({cat} rate on {d})", sources=SRC_VAT,
                qa={"operation": "extract_vat", "amount": A, "category": cat, "date": d.isoformat()})
    # net tax rate method
    T = {"fr": "Je suis au taux de la dette fiscale nette de {r} et mon chiffre d'affaires 2026 TTC est de {A}. Combien de TVA dois-je verser ?",
         "de": "Ich rechne mit dem Saldosteuersatz von {r} ab; mein Umsatz 2026 inkl. MWST beträgt {A}. Wie viel MWST muss ich abliefern?",
         "it": "Applico l'aliquota saldo del {r} e la mia cifra d'affari 2026 IVA inclusa è di {A}. Quanta IVA devo versare?",
         "en": "I use the net tax rate method at {r}; my 2026 turnover including VAT is {A}. How much VAT do I owe?"}
    for lang in lang_cycle(4):
        r = R.choice([0.6, 1.3, 2.1, 3.0, 3.7, 4.5, 5.3, 6.2, 6.8])
        A = R.choice([85000, 140000, 260000, 410000])
        add("vat", "swiss-vat", lang, T[lang].format(r=pct(r, lang), A=chf(A, lang)), A * r / 100,
            "CHF", ["result"], tol=0.05, truth=f"{A} x {r} %",
            sources=["LTVA art. 37 (net tax rate method: rate applied to turnover including VAT)", "Ordonnance du DFF sur les taux de la dette fiscale nette (SR 641.202.62), rates from 2024-01-01: 0.1, 0.6, 1.3, 2.1, 3.0, 3.7, 4.5, 5.3, 6.2, 6.8 %"],
            qa={"operation": "net_tax_rate_method", "turnover_incl_vat": A,
                "net_tax_rate": round(r / 100, 4), "date": "2026-06-30"})


# Payroll, 2026 (LAVS art. 5, LAI art. 3, LAPG art. 27, LACI art. 3, LPP art. 7, 8, 16)
FIRST_PILLAR = 0.053
ALV, ALV_CAP = 0.011, 148_200
BVG = {2026: (22_680, 26_460, 90_720, 3_780), 2027: (23_040, 26_880, 92_160, 3_840)}
AGE_CREDITS = [(25, 34, 0.07), (35, 44, 0.10), (45, 54, 0.15), (55, 65, 0.18)]
SRC_PAY = ["LAVS/LAI/LAPG: AHV 4.35 % + IV 0.7 % + EO 0.25 % per side", "LACI art. 3: ALV 1.1 % up to CHF 148,200",
           "LPP art. 7, 8, 16 and OPP 2 art. 5: entry threshold, coordination deduction, age credits (2026: 22,680 / 26,460 / 90,720 / 3,780; 2027: 23,040 / 26,880 / 92,160 / 3,840)"]


def employee_deductions(annual, age, year, nbu=0.0):
    entry, coord, cap, mincoord = BVG[year]
    d = annual * FIRST_PILLAR + min(annual, ALV_CAP) * ALV + min(annual, ALV_CAP) * nbu
    if age is not None and annual > entry:
        insured = max(min(annual, cap) - coord, mincoord)
        rate = next((r for lo, hi, r in AGE_CREDITS if lo <= age <= hi), 0.0)
        d += insured * rate / 2
    return d


def gen_payroll():
    T = {"fr": ["Je gagne {S} brut par mois ({n} salaires par an), j'ai {a} ans en {y}. La prime AANP est de {nbu}. Quel est mon salaire net par mois avec le minimum LPP légal ?",
                "Salaire brut mensuel {S}, {n} salaires, âge LPP {a} ans, année {y}, AANP {nbu} : quel net par versement (LPP minimum légal) ?"],
         "de": ["Ich verdiene {S} brutto pro Monat ({n} Löhne pro Jahr) und bin {y} {a} Jahre alt. NBU-Prämie {nbu}. Wie hoch ist mein Nettolohn pro Monat mit dem gesetzlichen BVG-Minimum?"],
         "it": ["Guadagno {S} lordi al mese ({n} mensilità), ho {a} anni nel {y}, premio INP {nbu}. Qual è il mio salario netto mensile con il minimo LPP legale?"],
         "en": ["Gross salary {S} a month, {n} salaries a year, BVG age {a} in {y}, non-occupational accident premium {nbu}. What is my net pay per salary with the legal minimum BVG contribution?"]}
    for lang in lang_cycle(14):
        S = R.choice([3800, 4500, 5200, 6100, 7000, 8300, 9500, 11000])
        n = R.choice([12, 12, 13])
        a = R.choice([23, 28, 33, 39, 47, 52, 58, 61])
        y = 2026
        nbu = R.choice([0.009, 0.012, 0.0135, 0.016])
        annual = S * n
        net = (annual - employee_deductions(annual, a, y, nbu)) / n
        q = pick(T, lang).format(S=chf(S, lang), n=n, a=a, y=y, nbu=pct(round(nbu * 100, 2), lang))
        add("pay", "swiss-payroll", lang, q, net, "CHF", ["net_per_salary"], tol=0.05,
            truth="gross - 5.3 % AHV/IV/EO - 1.1 % ALV - NBU - half the BVG age credit on the coordinated salary, per salary",
            sources=SRC_PAY,
            qa={"gross_salary": S, "salaries_per_year": n, "age": a, "year": y,
                "accident_nonoccupational_rate": nbu})
    # single items
    T = {"fr": "Combien l'employé paie-t-il de cotisations AVS/AI/APG par mois sur un salaire brut de {S} en {y} ?",
         "de": "Wie viel AHV/IV/EO-Beitrag zahlt der Arbeitnehmer pro Monat bei einem Bruttolohn von {S} im Jahr {y}?",
         "it": "Quanti contributi AVS/AI/IPG paga il dipendente al mese su un salario lordo di {S} nel {y}?",
         "en": "How much AHV/IV/EO does the employee pay per month on a gross salary of {S} in {y}?"}
    for lang in lang_cycle(4):
        S = R.choice([4200, 5600, 6800, 9100])
        add("pay", "swiss-payroll", lang, T[lang].format(S=chf(S, lang), y=2026), S * FIRST_PILLAR,
            "CHF", ["employee_deductions", {"item": "AHV/IV/EO"}, "per_salary"], tol=0.05,
            truth=f"{S} x 5.3 %", sources=SRC_PAY, qa={"gross_salary": S, "year": 2026})
    T = {"fr": "Quel est le salaire coordonné LPP minimal pour un salaire annuel de {S} en {y} ?",
         "de": "Wie hoch ist der koordinierte BVG-Lohn bei einem Jahreslohn von {S} im Jahr {y}?",
         "it": "Qual è il salario coordinato LPP per un salario annuo di {S} nel {y}?",
         "en": "What is the BVG coordinated salary for an annual salary of {S} in {y}?"}
    for lang in lang_cycle(4):
        S = R.choice([30000, 48000, 65000, 85000, 120000])
        y = R.choice([2026, 2027])
        entry, coord, cap, mincoord = BVG[y]
        v = max(min(S, cap) - coord, mincoord)
        add("pay", "swiss-payroll", lang, T[lang].format(S=chf(S, lang), y=y), v, "CHF",
            ["bvg_coordinated_salary"], tol=0.01, truth=f"max(min({S}, {cap}) - {coord}, {mincoord})",
            sources=SRC_PAY, qa={"gross_salary": S, "period": "year", "year": y, "age": 40})
    # batch
    T = {"fr": "Mon équipe en {y} : {lst}, tous payés 12 fois par an. Quel est le total annuel des salaires nets, avec le minimum LPP légal et sans assurance accident ?",
         "de": "Mein Team {y}: {lst}, alle 12 Löhne pro Jahr. Wie hoch ist die Summe der Nettolöhne pro Jahr (BVG-Minimum, ohne Unfallversicherung)?",
         "it": "Il mio team nel {y}: {lst}, tutti con 12 mensilità. Qual è il totale annuo dei salari netti (minimo LPP, senza assicurazione infortuni)?",
         "en": "My team in {y}: {lst}, all paid 12 times a year. What is the total annual net pay (legal minimum BVG, no accident insurance)?"}
    W = {"fr": "{n}, {s} par mois, {a} ans", "de": "{n}, {s} pro Monat, {a} Jahre",
         "it": "{n}, {s} al mese, {a} anni", "en": "{n}, {s} a month, age {a}"}
    for lang in lang_cycle(6):
        staff = [(nm, R.choice([4200, 5000, 6200, 7400, 8800]), R.choice([24, 31, 38, 45, 56]))
                 for nm in R.sample(["Anna", "Luca", "Marc", "Sofia", "Jonas", "Elena"], R.choice([2, 3, 4]))]
        total = sum(s * 12 - employee_deductions(s * 12, a, 2026) for _, s, a in staff)
        lst = "; ".join(W[lang].format(n=nm, s=chf(s, lang), a=a) for nm, s, a in staff)
        add("pay", "swiss-payroll-batch", lang, T[lang].format(y=2026, lst=lst), total, "CHF",
            ["total_net_annual"], tol=0.1, truth="sum of (gross - 5.3 % - 1.1 % - half BVG credit) over the team",
            sources=SRC_PAY, qa={"year": 2026, "employees": [
                {"name": nm, "gross_salary": s, "age": a} for nm, s, a in staff]})


def ahv_monthly(income, year, years=44):
    mn = {2026: 1260, 2027: 1280}[year]
    if income <= 36 * mn:
        full = 74 / 100 * mn + 13 / 600 * income
    else:
        full = 104 / 100 * mn + 8 / 600 * income
    full = min(max(full, mn), 2 * mn)
    return full * years / 44


def gen_pension():
    SRC = ["LAVS art. 34 (pension formula); minimum pension 1,260 (2026) / 1,280 (2027), maximum twice that",
           "LAVS art. 34bis (13th pension from 2026: one twelfth of the year's pensions)", "LAVS art. 29bis/38: partial pension = full pension x years / 44 (approximation of scale 1-44)"]
    T = {"fr": "Revenu annuel moyen déterminant {I}, {yrs}. Quelle rente AVS mensuelle en {y} ?",
         "de": "Massgebendes durchschnittliches Jahreseinkommen {I}, {yrs}. Wie hoch ist die monatliche AHV-Rente {y}?",
         "it": "Reddito annuo medio determinante {I}, {yrs}. Quale rendita AVS mensile nel {y}?",
         "en": "Average annual AHV income {I}, {yrs}. What monthly AHV pension in {y}?"}
    FULL = {"fr": "carrière complète", "de": "volle Beitragsdauer", "it": "carriera completa", "en": "full contribution record"}
    PART = {"fr": "{k} années de cotisation sur 44", "de": "{k} von 44 Beitragsjahren", "it": "{k} anni di contribuzione su 44", "en": "{k} of 44 contribution years"}
    for lang in lang_cycle(10):
        I = R.choice([18000, 30000, 42000, 55000, 70000, 85000, 100000])
        y = R.choice([2026, 2027])
        k = 44 if R.random() < 0.7 else R.choice([30, 36, 40])
        yrs = FULL[lang] if k == 44 else PART[lang].format(k=k)
        v = ahv_monthly(I, y, k)
        add("pen", "swiss-pension-estimate", lang, T[lang].format(I=chf(I, lang), yrs=yrs, y=y), v,
            "CHF", ["ahv_monthly"], tol=0.5, truth=f"art. 34 formula, income {I}, year {y}, x {k}/44",
            sources=SRC, qa={"average_income": I, "contribution_years": k, "year": y})
    T = {"fr": "Avec un revenu moyen de {I} et une carrière complète, combien d'AVS au total sur l'année {y}, 13e rente comprise ?",
         "de": "Durchschnittseinkommen {I}, volle Beitragsdauer: wie viel AHV erhalte ich im Jahr {y} insgesamt, inklusive 13. AHV-Rente?",
         "it": "Con un reddito medio di {I} e carriera completa, quanta AVS in totale nel {y}, tredicesima inclusa?",
         "en": "With average income {I} and a full record, how much AHV in total over {y}, 13th pension included?"}
    for lang in lang_cycle(4):
        I = R.choice([35000, 60000, 90000])
        y = R.choice([2026, 2027])
        v = ahv_monthly(I, y) * 13
        add("pen", "swiss-pension-estimate", lang, T[lang].format(I=chf(I, lang), y=y), v, "CHF",
            ["ahv_annual_with_13th"], tol=1.0, truth="monthly pension x 12 + 13th pension (one month)",
            sources=SRC, qa={"average_income": I, "contribution_years": 44, "year": y})


def gen_pillar3a():
    LIM = {2026: (7258, 36288), 2027: (7373, 36864)}
    SRC = ["OPP 3 art. 7 al. 1 (SR 831.461.3); limits 7,258 / 36,288 (2025-2026), 7,373 / 36,864 (2027)"]
    T1 = {"fr": "Salarié affilié à une caisse de pension, je verse le maximum au 3e pilier A en {y}. Taux marginal d'imposition {t}. Combien d'impôts j'économise ?",
          "de": "Angestellt mit Pensionskasse, ich zahle {y} den Maximalbetrag in die Säule 3a ein. Grenzsteuersatz {t}. Wie viel Steuern spare ich?",
          "it": "Dipendente con cassa pensione, verso il massimo nel pilastro 3a nel {y}. Aliquota marginale {t}. Quante imposte risparmio?",
          "en": "Employee with a pension fund, paying the maximum into pillar 3a in {y}, marginal tax rate {t}. How much tax do I save?"}
    T2 = {"fr": "Indépendant sans 2e pilier, revenu net {E} en {y}, taux marginal {t}. Combien d'impôts j'économise en versant le maximum au 3e pilier ?",
          "de": "Selbständig ohne Pensionskasse, Nettoeinkommen {E} im Jahr {y}, Grenzsteuersatz {t}. Wie viel Steuern spare ich mit dem Maximum in der Säule 3a?",
          "it": "Indipendente senza secondo pilastro, reddito netto {E} nel {y}, aliquota marginale {t}. Quanto risparmio versando il massimo nel 3a?",
          "en": "Self-employed without a pension fund, net income {E} in {y}, marginal rate {t}. How much tax do I save paying the maximum into pillar 3a?"}
    for i, lang in enumerate(lang_cycle(10)):
        y = R.choice([2026, 2027])
        t = R.choice([18, 22, 25, 28, 32, 35])
        small, big = LIM[y]
        if i % 2 == 0:
            v = small * t / 100
            q = T1[lang].format(y=y, t=pct(t, lang))
            qa = {"year": y, "has_pension_fund": True, "marginal_tax_rate": t / 100}
            truth = f"{small} x {t} %"
        else:
            E = R.choice([60000, 95000, 150000, 210000])
            ded = min(0.2 * E, big)
            v = ded * t / 100
            q = T2[lang].format(E=chf(E, lang), y=y, t=pct(t, lang))
            qa = {"year": y, "has_pension_fund": False, "earned_income": E, "marginal_tax_rate": t / 100}
            truth = f"min(20 % x {E}, {big}) x {t} %"
        add("p3a", "swiss-pillar-3a", lang, q, v, "CHF", ["tax_saving"], tol=0.01, truth=truth,
            sources=SRC, qa=qa)


FAM_SIMPLE = {"BE": (250, 310), "UR": (240, 290), "SZ": (230, 280), "OW": (220, 270), "NW": (258, 311),
              "GL": (215, 268), "SO": (215, 268), "BS": (275, 325), "BL": (215, 268), "SH": (230, 290),
              "AR": (230, 280), "AI": (245, 298), "SG": (245, 298), "GR": (240, 290), "AG": (225, 278),
              "TG": (215, 280), "TI": (215, 268), "JU": (275, 325)}
CANTON_NAME = {
    "BE": {"fr": "Berne", "de": "Bern", "it": "Berna", "en": "Bern"}, "UR": {"fr": "Uri", "de": "Uri", "it": "Uri", "en": "Uri"},
    "SZ": {"fr": "Schwytz", "de": "Schwyz", "it": "Svitto", "en": "Schwyz"}, "OW": {"fr": "Obwald", "de": "Obwalden", "it": "Obvaldo", "en": "Obwalden"},
    "NW": {"fr": "Nidwald", "de": "Nidwalden", "it": "Nidvaldo", "en": "Nidwalden"}, "GL": {"fr": "Glaris", "de": "Glarus", "it": "Glarona", "en": "Glarus"},
    "SO": {"fr": "Soleure", "de": "Solothurn", "it": "Soletta", "en": "Solothurn"}, "BS": {"fr": "Bâle-Ville", "de": "Basel-Stadt", "it": "Basilea Città", "en": "Basel-Stadt"},
    "BL": {"fr": "Bâle-Campagne", "de": "Basel-Landschaft", "it": "Basilea Campagna", "en": "Basel-Landschaft"}, "SH": {"fr": "Schaffhouse", "de": "Schaffhausen", "it": "Sciaffusa", "en": "Schaffhausen"},
    "AR": {"fr": "Appenzell Rhodes-Extérieures", "de": "Appenzell Ausserrhoden", "it": "Appenzello Esterno", "en": "Appenzell Ausserrhoden"},
    "AI": {"fr": "Appenzell Rhodes-Intérieures", "de": "Appenzell Innerrhoden", "it": "Appenzello Interno", "en": "Appenzell Innerrhoden"},
    "SG": {"fr": "Saint-Gall", "de": "St. Gallen", "it": "San Gallo", "en": "St. Gallen"}, "GR": {"fr": "Grisons", "de": "Graubünden", "it": "Grigioni", "en": "Graubünden"},
    "AG": {"fr": "Argovie", "de": "Aargau", "it": "Argovia", "en": "Aargau"}, "TG": {"fr": "Thurgovie", "de": "Thurgau", "it": "Turgovia", "en": "Thurgau"},
    "TI": {"fr": "Tessin", "de": "Tessin", "it": "Ticino", "en": "Ticino"}, "JU": {"fr": "Jura", "de": "Jura", "it": "Giura", "en": "Jura"},
    "ZH": {"fr": "Zurich", "de": "Zürich", "it": "Zurigo", "en": "Zurich"}, "VD": {"fr": "Vaud", "de": "Waadt", "it": "Vaud", "en": "Vaud"},
    "FR": {"fr": "Fribourg", "de": "Freiburg", "it": "Friburgo", "en": "Fribourg"}, "LU": {"fr": "Lucerne", "de": "Luzern", "it": "Lucerna", "en": "Lucerne"},
    "GE": {"fr": "Genève", "de": "Genf", "it": "Ginevra", "en": "Geneva"}, "ZG": {"fr": "Zoug", "de": "Zug", "it": "Zugo", "en": "Zug"},
}


def family_amount(canton, kids):
    """kids: list of (age, in_training). OFAS 2026 table, footnotes for ZH, LU, FR, VD."""
    total = 0
    ordered = sorted(kids, key=lambda k: -k[0])
    for rank, (age, training) in enumerate(ordered, start=1):
        if canton in FAM_SIMPLE:
            c, t = FAM_SIMPLE[canton]
        elif canton in ("ZH", "LU"):
            c, t = ({"ZH": 215, "LU": 215}[canton] if age <= 12 else {"ZH": 268, "LU": 260}[canton]), 268
        elif canton == "FR":
            c, t = (265, 325) if rank <= 2 else (285, 345)
        elif canton == "VD":
            c, t = (322, 425) if rank <= 2 else (365, 468)
        total += t if training else c
    return total


def gen_family():
    SRC = ["OFAS, Genres et montants des allocations familiales 2026, Tableau 1 (PDF of 2025-12-12)"]
    KID = {"fr": ("{a} ans", "{a} ans (en apprentissage)", "{a} ans (aux études)"),
           "de": ("{a} Jahre", "{a} Jahre (in der Lehre)", "{a} Jahre (im Studium)"),
           "it": ("{a} anni", "{a} anni (apprendista)", "{a} anni (studente)"),
           "en": ("{a}", "{a} (apprentice)", "{a} (student)")}
    T = {"fr": ["Je travaille dans le canton de {c}. Combien d'allocations familiales par mois en 2026 pour mes enfants de {k} ?",
                "Allocations familiales 2026, employeur dans le canton de {c}, enfants : {k}. Montant mensuel total ?"],
         "de": ["Mein Arbeitgeber ist im Kanton {c}. Wie viel Familienzulagen pro Monat gibt es 2026 für meine Kinder ({k})?"],
         "it": ["Lavoro nel Canton {c}. Quanti assegni familiari al mese nel 2026 per i miei figli di {k}?"],
         "en": ["I work in the canton of {c}. How much family allowance per month in 2026 for my children aged {k}?"]}
    cantons = list(FAM_SIMPLE) + ["ZH", "ZH", "LU", "FR", "VD", "VD"]
    for lang in lang_cycle(14):
        c = R.choice(cantons)
        n = R.choice([1, 2, 2, 3])
        kids = []
        for _ in range(n):
            if R.random() < 0.3:
                kids.append((R.choice([17, 18, 19, 21, 23]), True))
            else:
                kids.append((R.choice([1, 3, 5, 8, 10, 11, 13, 14]), False))
        v = family_amount(c, kids)
        desc = ", ".join(KID[lang][0 if not tr else R.choice([1, 2])].format(a=a) for a, tr in kids)
        q = pick(T, lang).format(c=CANTON_NAME[c][lang], k=desc)
        add("fam", "swiss-family-allowances", lang, q, v, "CHF", ["monthly_total"], tol=0,
            truth=f"{c} 2026: child / training amounts per child (rank by age for FR/VD)",
            sources=SRC, qa={"canton": c, "year": 2026, "children": [
                {"age": a, "in_training": tr} for a, tr in kids]})


def gen_lamal():
    SRC = ["OAMal art. 93 (deductibles 300-2,500 adults, 0-600 children), art. 103 (10 % co-payment, max 700 adults / 350 children)"]
    T = {"fr": "Ma prime mensuelle est de {p1} avec la franchise de {d1} et de {p2} avec la franchise de {d2}. Je prévois environ {C} de frais médicaux par an. Quel est le coût annuel total de l'option la moins chère ?",
         "de": "Meine Monatsprämie beträgt {p1} mit Franchise {d1} und {p2} mit Franchise {d2}. Ich erwarte rund {C} Arztkosten pro Jahr. Was kostet die günstigere Variante insgesamt pro Jahr?",
         "it": "Il mio premio mensile è {p1} con franchigia {d1} e {p2} con franchigia {d2}. Prevedo circa {C} di spese mediche all'anno. Qual è il costo annuo totale dell'opzione più conveniente?",
         "en": "My monthly premium is {p1} with the {d1} deductible and {p2} with the {d2} deductible. I expect about {C} of medical costs a year. What is the total yearly cost of the cheaper option?"}
    for lang in lang_cycle(10):
        d1, d2 = 300, R.choice([1500, 2000, 2500])
        p1 = R.choice([380, 420, 465, 510])
        p2 = round(p1 - (d2 - 300) / 12 * R.uniform(0.75, 0.95), 1)
        C = R.choice([300, 800, 1500, 2500, 4000, 8000])

        def total(p, d):
            return 12 * p + min(C, d) + min(0.1 * max(C - d, 0), 700)
        v = min(total(p1, d1), total(p2, d2))
        q = T[lang].format(p1=chf(p1, lang), p2=chf(p2, lang), d1=num(d1, lang), d2=num(d2, lang),
                           C=chf(C, lang))
        add("lamal", "swiss-lamal-deductible", lang, q, v, "CHF", ["best_total"], tol=0.05,
            truth="min over options of 12 x premium + min(costs, deductible) + min(10 % of the rest, 700)",
            sources=SRC, qa={"options": [{"deductible": d1, "premium": p1}, {"deductible": d2, "premium": p2}],
                             "premium_period": "month", "expected_costs": C})


# =========================================================================== employment
def end_of_month(y, m):
    nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)


def gen_notice():
    SRC = ["CO art. 335b (probation: 7 days)", "CO art. 335c al. 1 (1, 2, 3 months to the end of a month by year of service)"]
    T = {"fr": ["Je travaille chez mon employeur depuis le {s}. {who} le congé par lettre reçue le {r}. Quel est le dernier jour de mon contrat, selon les délais légaux ?",
                "Engagée le {s}, {who2} ; la lettre a été reçue le {r}. Jusqu'à quand court le contrat (délais du CO) ?"],
         "de": ["Ich arbeite seit dem {s} im Betrieb. {who} – die Kündigung kam am {r} an. Wann endet das Arbeitsverhältnis nach den gesetzlichen Fristen?"],
         "it": ["Lavoro per il mio datore di lavoro dal {s}. {who}: la lettera è arrivata il {r}. Qual è l'ultimo giorno del contratto secondo i termini legali?"],
         "en": ["I have worked for my employer since {s}. {who}; the letter was received on {r}. What is my last day under the statutory notice periods?"]}
    WHO = {"employer": {"fr": "Mon employeur m'a donné", "de": "Mein Arbeitgeber hat mir gekündigt", "it": "Il datore di lavoro mi ha licenziato", "en": "My employer dismissed me"},
           "employee": {"fr": "J'ai donné", "de": "Ich habe selbst gekündigt", "it": "Mi sono dimesso", "en": "I resigned"}}
    WHO2 = {"employer": "mon employeur m'a licenciée", "employee": "j'ai donné ma démission"}
    cases = [(dt.date(2019, 3, 1), dt.date(2027, 1, 15)), (dt.date(2026, 5, 1), dt.date(2027, 2, 10)),
             (dt.date(2012, 8, 1), dt.date(2027, 3, 3)), (dt.date(2021, 9, 15), dt.date(2027, 4, 22)),
             (dt.date(2015, 1, 1), dt.date(2027, 5, 31)), (dt.date(2026, 3, 1), dt.date(2027, 1, 29)),
             (dt.date(2010, 11, 1), dt.date(2027, 6, 14)), (dt.date(2023, 2, 1), dt.date(2027, 2, 27)),
             (dt.date(2025, 10, 1), dt.date(2027, 3, 18)), (dt.date(2017, 6, 1), dt.date(2027, 7, 9))]
    for lang, (s, r) in zip(lang_cycle(len(cases)), cases):
        by = R.choice(["employer", "employee"])
        # year of service at the receipt date; cases chosen far from anniversaries
        years = (r - s).days / 365.25
        months = 1 if years < 1 else 2 if years < 9 else 3
        m = r.month + months
        end = end_of_month(r.year + (m - 1) // 12, (m - 1) % 12 + 1)
        tpl = pick(T, lang)
        q = tpl.format(s=date(s, lang), r=date(r, lang), who=WHO[by][lang], who2=WHO2[by])
        add("emp", "swiss-notice-period", lang, q, ymd(end), "date (yyyymmdd)", ["end_yyyymmdd"], tol=0,
            truth=f"{years:.1f} years of service -> {months} month(s) to the end of a month after {r}",
            sources=SRC, qa={"employment_start": s.isoformat(), "notice_received": r.isoformat(),
                             "terminated_by": by})
    T = {"fr": "J'ai commencé le {s} et mon employeur me licencie pendant le temps d'essai, lettre reçue le {r}. Quel est mon dernier jour ?",
         "de": "Stellenantritt am {s}, Kündigung durch den Arbeitgeber in der Probezeit, erhalten am {r}. Was ist mein letzter Arbeitstag?",
         "it": "Ho iniziato il {s} e sono stato licenziato durante il periodo di prova, lettera ricevuta il {r}. Qual è il mio ultimo giorno?",
         "en": "I started on {s} and was dismissed during probation, letter received on {r}. What is my last day?"}
    for lang in lang_cycle(4):
        s = dt.date(2027, R.randint(1, 9), 1)
        r = s + dt.timedelta(days=R.randint(5, 25))
        end = r + dt.timedelta(days=7)
        add("emp", "swiss-notice-period", lang, T[lang].format(s=date(s, lang), r=date(r, lang)),
            ymd(end), "date (yyyymmdd)", ["end_yyyymmdd"], tol=0, truth="probation: 7 days from receipt",
            sources=SRC, qa={"employment_start": s.isoformat(), "notice_received": r.isoformat(),
                             "terminated_by": "employer"})


def gen_vacation():
    SRC = ["CO art. 329a (4 weeks, 5 weeks up to age 20, pro rata temporis)"]
    T = {"fr": "J'ai {a} ans et je travaille {d} jours par semaine. Combien de jours de vacances au minimum légal pour une année complète ?",
         "de": "Ich bin {a} Jahre alt und arbeite {d} Tage pro Woche. Wie viele Ferientage habe ich mindestens für ein ganzes Jahr?",
         "it": "Ho {a} anni e lavoro {d} giorni alla settimana. Quanti giorni di vacanza minimi per un anno intero?",
         "en": "I'm {a} and work {d} days a week. What is my statutory minimum of holiday days for a full year?"}
    for lang in lang_cycle(6):
        a = R.choice([17, 19, 25, 34, 48, 60])
        d = R.choice([2, 3, 4, 5])
        v = (5 if a <= 20 else 4) * d
        add("emp", "swiss-vacation-days", lang, T[lang].format(a=a, d=d), v, "days",
            ["entitlement_days"], tol=0.01, truth=f"{5 if a <= 20 else 4} weeks x {d} days",
            sources=SRC, qa={"age": a, "days_per_week": d, "year": 2027})
    T = {"fr": "J'ai commencé mon emploi le {s}, à {d} jours par semaine, j'ai {a} ans. Combien de jours de vacances au minimum pour {y} ?",
         "de": "Ich habe am {s} angefangen, {d} Tage pro Woche, ich bin {a}. Wie viele Ferientage stehen mir {y} mindestens zu?",
         "it": "Ho iniziato il {s}, {d} giorni alla settimana, ho {a} anni. Quanti giorni di vacanza minimi nel {y}?",
         "en": "I started on {s}, {d} days a week, aged {a}. What is my minimum holiday entitlement for {y}?"}
    for lang in lang_cycle(6):
        y = 2027
        mth = R.choice([3, 4, 7, 9, 10])
        s = dt.date(y, mth, 1)
        d = R.choice([4, 5])
        a = R.choice([22, 30, 45])
        v = 4 * d * (13 - mth) / 12
        add("emp", "swiss-vacation-days", lang, T[lang].format(s=date(s, lang), d=d, a=a, y=y), v,
            "days", ["entitlement_days"], tol=0.05, truth=f"4 weeks x {d} days x {13 - mth}/12",
            sources=SRC, qa={"age": a, "days_per_week": d, "year": y, "start": s.isoformat()})


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return dt.date(y, month, day)


def holidays(canton, y):
    E = easter(y)
    d = dt.date
    sep1 = d(y, 9, 1)
    first_sun_sep = sep1 + dt.timedelta(days=(6 - sep1.weekday()) % 7)
    third_sun_sep = first_sun_sep + dt.timedelta(days=14)
    common = {d(y, 1, 1), E + dt.timedelta(1), E + dt.timedelta(39), E + dt.timedelta(50), d(y, 8, 1), d(y, 12, 25)}
    extra = {
        "ZH": {E - dt.timedelta(2), d(y, 5, 1), d(y, 12, 26)},
        "BE": {d(y, 1, 2), E - dt.timedelta(2), d(y, 12, 26)},
        "GE": {E - dt.timedelta(2), first_sun_sep + dt.timedelta(4), d(y, 12, 31)},
        "VD": {d(y, 1, 2), E - dt.timedelta(2), third_sun_sep + dt.timedelta(1)},
        "TI": {d(y, 1, 6), d(y, 3, 19), d(y, 5, 1), E + dt.timedelta(60), d(y, 6, 29), d(y, 8, 15),
               d(y, 11, 1), d(y, 12, 8), d(y, 12, 26)},
    }[canton]
    return common | extra


def gen_workdays():
    SRC = {"ZH": "Ruhetagsgesetz ZH (LS 822.4)", "BE": "Gesetz über die Ruhe an öffentlichen Feiertagen BE (BSG 555.1)",
           "GE": "Loi sur les jours fériés GE (J 1 45)", "VD": "Loi sur les jours fériés VD (BLV 822.13)",
           "TI": "Legge sul riposo festivo TI (RL 843.200)"}
    T = {"fr": "Combien de jours ouvrables (lundi-vendredi, hors jours fériés) entre le {a} et le {b} dans le canton de {c} ?",
         "de": "Wie viele Arbeitstage (Montag bis Freitag ohne Feiertage) gibt es vom {a} bis {b} im Kanton {c}?",
         "it": "Quanti giorni lavorativi (lunedì-venerdì, festivi esclusi) dal {a} al {b} nel Canton {c}?",
         "en": "How many working days (Monday to Friday, excluding public holidays) from {a} to {b} in the canton of {c}?"}
    for lang in lang_cycle(14):
        c = R.choice(["ZH", "BE", "GE", "VD", "TI"])
        if lang == "it" and R.random() < 0.6:
            c = "TI"
        y = 2027
        start = dt.date(y, R.randint(1, 11), R.choice([1, 1, 4, 10]))
        end = start + dt.timedelta(days=R.randint(20, 75))
        hol = holidays(c, y)
        n = sum(1 for k in range((end - start).days + 1)
                if (x := start + dt.timedelta(k)).weekday() < 5 and x not in hol)
        q = T[lang].format(a=date(start, lang), b=date(end, lang), c=CANTON_NAME[c][lang])
        add("emp", "swiss-working-days", lang, q, n, "days", ["working_days"], tol=0,
            truth=f"weekdays from {start} to {end} inclusive minus {c} public holidays on weekdays",
            sources=[SRC[c], "Easter by the Gregorian computus"],
            qa={"operation": "count", "canton": c, "start": start.isoformat(), "end": end.isoformat()})


def gen_parental():
    SRC = ["LAPG art. 16e-16f (maternity: 98 days, 80 %), 16i-16k (other parent: 14 days)",
           "LAPG art. 16f / 16k: maximum CHF 220 a day", "RAPG art. 5: monthly salary / 30 = daily income"]
    T = {"fr": {"mother": "Je suis salariée, {S} brut par mois. Combien toucherai-je au total pendant mon congé maternité (APG) ?",
                "other_parent": "Je suis le père, salarié à {S} par mois. Combien d'APG au total pour le congé de l'autre parent ?"},
         "de": {"mother": "Ich bin angestellt mit {S} brutto pro Monat. Wie viel Mutterschaftsentschädigung (EO) erhalte ich insgesamt?",
                "other_parent": "Ich bin der Vater, Monatslohn {S}. Wie viel EO bekomme ich insgesamt für den Urlaub des andern Elternteils?"},
         "it": {"mother": "Sono dipendente con {S} lordi al mese. Quanto ricevo in totale di IPG durante il congedo di maternità?",
                "other_parent": "Sono il padre, salario {S} al mese. Quanto ricevo in totale di IPG per il congedo dell'altro genitore?"},
         "en": {"mother": "I'm employed on {S} gross a month. How much maternity allowance (EO) do I get in total?",
                "other_parent": "I'm the father, earning {S} a month. How much EO do I get in total for the other-parent leave?"}}
    for lang in lang_cycle(10):
        parent = R.choice(["mother", "mother", "other_parent"])
        S = R.choice([3900, 5100, 6400, 7500, 9000, 12000])
        daily = min(0.8 * S / 30, 220)
        days = 98 if parent == "mother" else 14
        v = daily * days
        add("emp", "swiss-parental-leave", lang, T[lang][parent].format(S=chf(S, lang)), v, "CHF",
            ["total"], tol=days * 0.5 + 0.01, truth=f"min(80 % x {S}/30, 220) x {days} days",
            sources=SRC, qa={"parent": parent, "monthly_salary": S})


# =========================================================================== housing
def gen_mortgage():
    SRC = ["Swiss Bankers Association minimum requirements (equity >= 20 %, amortise to 2/3 within 15 years)",
           "bank practice: imputed rate 5 %, running costs 1 % of the price, burden <= 1/3 of gross income"]
    T1 = {"fr": "Nous voulons acheter un logement à {P} avec {E} de fonds propres, revenu brut du ménage {Y} par an. Quelle part du revenu représentent les charges théoriques ?",
          "de": "Wir möchten eine Wohnung für {P} kaufen, Eigenkapital {E}, Bruttoeinkommen {Y} pro Jahr. Wie hoch ist die Tragbarkeit (Anteil am Einkommen)?",
          "it": "Vogliamo comprare un appartamento a {P} con {E} di fondi propri e un reddito lordo di {Y} all'anno. Quale quota del reddito rappresentano i costi teorici?",
          "en": "We want to buy a home for {P} with {E} of equity and a gross household income of {Y} a year. What share of income do the imputed costs take?"}
    for lang in lang_cycle(6):
        P = R.choice([650000, 800000, 950000, 1200000, 1500000])
        E = round(P * R.uniform(0.2, 0.35), -4)
        Y = R.choice([110000, 140000, 180000, 220000])
        L = P - E
        cost = 0.05 * L + max(L - 2 * P / 3, 0) / 15 + 0.01 * P
        add("house", "swiss-mortgage-affordability", lang, T1[lang].format(P=chf(P, lang), E=chf(E, lang), Y=chf(Y, lang)),
            cost / Y * 100, "percent", ["burden_ratio"], tol=0.05, scale=100,
            truth="(5 % x loan + (loan - 2/3 price)/15 + 1 % x price) / income", sources=SRC,
            qa={"price": P, "equity": E, "gross_income": Y})
    T2 = {"fr": "Avec {E} de fonds propres et un revenu brut de {Y} par an, quel prix maximal puis-je payer selon les règles usuelles des banques ?",
          "de": "Mit {E} Eigenkapital und {Y} Bruttoeinkommen pro Jahr: welchen Kaufpreis kann ich nach den üblichen Bankregeln höchstens tragen?",
          "it": "Con {E} di fondi propri e un reddito lordo di {Y} all'anno, qual è il prezzo massimo secondo le regole usuali delle banche?",
          "en": "With {E} of equity and gross income of {Y} a year, what is the highest price I can afford under the usual bank rules?"}
    for lang in lang_cycle(4):
        E = R.choice([150000, 200000, 300000, 400000])
        Y = R.choice([100000, 130000, 160000, 200000])
        # 0.05 (P - E) + (P/3 - E)/15 + 0.01 P = Y/3  (P/3 > E assumed, checked below)
        P = (Y / 3 + 0.05 * E + E / 15) / (0.05 + 1 / 45 + 0.01)
        if P / 3 <= E:  # loan within two thirds: no amortisation
            P = (Y / 3 + 0.05 * E) / 0.06
        P = min(P, 5 * E)
        add("house", "swiss-mortgage-affordability", lang, T2[lang].format(E=chf(E, lang), Y=chf(Y, lang)),
            P, "CHF", ["max_price"], tol=1.0,
            truth="solve 5 % (P - E) + (P - E - 2P/3)/15 + 1 % P = Y/3, capped at 5 x equity", sources=SRC,
            qa={"equity": E, "gross_income": Y})


REF_RATES = [(dt.date(2008, 9, 10), 3.50), (dt.date(2009, 6, 3), 3.25), (dt.date(2009, 9, 2), 3.00),
             (dt.date(2010, 12, 2), 2.75), (dt.date(2011, 12, 2), 2.50), (dt.date(2012, 6, 2), 2.25),
             (dt.date(2013, 9, 3), 2.00), (dt.date(2015, 6, 2), 1.75), (dt.date(2017, 6, 2), 1.50),
             (dt.date(2020, 3, 3), 1.25), (dt.date(2023, 6, 2), 1.50), (dt.date(2023, 12, 2), 1.75),
             (dt.date(2025, 3, 4), 1.50), (dt.date(2025, 9, 2), 1.25)]


def ref_rate(d):
    return [r for since, r in REF_RATES if since <= d][-1]


def gen_rent():
    SRC = ["OFL/BWO reference rate table (published 2026-12-01)", "OBLF art. 13 al. 1 (+3 % per quarter point below 5 %; reductions by the inverse: 1 - 1/(1 + 3 % x k))"]
    T = {"fr": "Mon loyer net de {N} par mois a été fixé en {m}. En décembre 2026, de combien de francs par mois peut-il {verb} au maximum à cause du seul taux de référence ?",
         "de": "Meine Nettomiete von {N} pro Monat wurde im {m} festgelegt. Um wie viele Franken pro Monat darf sie im Dezember 2026 allein wegen des Referenzzinssatzes höchstens {verb}?",
         "it": "Il mio affitto netto di {N} al mese è stato fissato a {m}. A dicembre 2026, di quanti franchi al mese può {verb} al massimo solo per il tasso di riferimento?",
         "en": "My net rent of {N} a month was set in {m}. In December 2026, by how many francs a month can it {verb} at most because of the reference rate alone?"}
    VERB = {"down": {"fr": "baisser", "de": "sinken", "it": "diminuire", "en": "go down"},
            "up": {"fr": "augmenter", "de": "steigen", "it": "aumentare", "en": "go up"}}
    now = dt.date(2026, 12, 15)
    cur = ref_rate(now)
    choices = [dt.date(2024, 3, 1), dt.date(2024, 9, 1), dt.date(2023, 7, 1), dt.date(2025, 5, 1),
               dt.date(2016, 4, 1), dt.date(2014, 2, 1), dt.date(2018, 10, 1), dt.date(2021, 6, 1)]
    for lang, when in zip(lang_cycle(len(choices)), choices):
        base = ref_rate(when)
        k = round((base - cur) / 0.25)
        N = R.choice([1350, 1600, 1850, 2100, 2450, 2900])
        if k > 0:
            change = -N * (1 - 1 / (1 + 0.03 * k))
            direction = "down"
        elif k < 0:
            change = N * 0.03 * (-k)
            direction = "up"
        else:
            continue
        q = T[lang].format(N=chf(N, lang), m=month_year(when.month, when.year, lang),
                           verb=VERB[direction][lang])
        add("house", "swiss-rent-adjustment", lang, q, change, "CHF (negative = reduction)",
            ["change_amount"], tol=0.05,
            truth=f"basis {base} % ({when}) -> {cur} % (Dec 2026): {k} quarter points",
            sources=SRC, qa={"net_rent": N, "basis_date": when.isoformat(), "date": now.isoformat()})
    T = {"fr": "Loyer net actuel {N}, basé sur un taux de référence de {b}. Avec le taux de {c}, quel nouveau loyer maximal (sans renchérissement ni frais) ?",
         "de": "Aktuelle Nettomiete {N}, Basis Referenzzinssatz {b}. Bei einem Satz von {c}: wie hoch ist die neue Miete (ohne Teuerung und Kosten)?",
         "it": "Affitto netto attuale {N}, basato su un tasso di riferimento del {b}. Con il tasso al {c}, quale nuovo affitto (senza rincaro né costi)?",
         "en": "Current net rent {N}, based on a reference rate of {b}. At a rate of {c}, what is the new rent (no inflation or cost items)?"}
    for lang in lang_cycle(4):
        b = R.choice([1.25, 1.5, 1.75, 2.0])
        c = R.choice([x for x in (1.25, 1.5, 1.75, 2.0, 2.25) if x != b])
        k = round((b - c) / 0.25)
        N = R.choice([1400, 1750, 2200, 2600])
        new = N / (1 + 0.03 * k) if k > 0 else N * (1 + 0.03 * -k)
        q = T[lang].format(N=chf(N, lang), b=pct(b, lang), c=pct(c, lang))
        add("house", "swiss-rent-adjustment", lang, q, new, "CHF", ["new_rent"], tol=0.05,
            truth=f"{b} % -> {c} %: {k} quarter points", sources=SRC,
            qa={"net_rent": N, "basis_rate": b / 100})


# =========================================================================== QR-bill
def qrr_check_digit(digits):
    table = [0, 9, 4, 6, 8, 2, 7, 1, 3, 5]
    carry = 0
    for ch in digits:
        carry = table[(carry + int(ch)) % 10]
    return (10 - carry) % 10


def scor_check(base):
    n = int("".join(str(int(c, 36)) for c in base + "RF00"))
    return 98 - n % 97


def gen_qr():
    SRC = ["SIX Swiss Implementation Guidelines QR-bill 2.3: QR reference = 26 digits + recursive mod 10 check digit",
           "ISO 11649 Creditor Reference: check digits = 98 - (reference + 'RF00' as digits) mod 97"]
    T1 = {"fr": "Quel est le chiffre de contrôle de la référence QR qui commence par {b} (26 chiffres) ?",
          "de": "Welche Prüfziffer hat die QR-Referenz mit den 26 Stellen {b}?",
          "it": "Qual è la cifra di controllo del riferimento QR con le prime 26 cifre {b}?",
          "en": "What is the check digit of the QR reference whose first 26 digits are {b}?"}
    T2 = {"fr": "Je veux créer une référence créancier RF pour la facture « {b} ». Quels sont les deux chiffres de contrôle ?",
          "de": "Ich möchte eine RF-Creditor-Referenz für die Rechnung «{b}» erstellen. Wie lauten die beiden Prüfziffern?",
          "it": "Voglio creare un riferimento creditore RF per la fattura «{b}». Quali sono le due cifre di controllo?",
          "en": "I want an RF creditor reference for invoice '{b}'. What are the two check digits?"}
    for i, lang in enumerate(lang_cycle(10)):
        if i % 2 == 0:
            b = "".join(str(R.randint(0, 9)) for _ in range(26))
            v = qrr_check_digit(b)
            add("qr", "swiss-qr-bill", lang, T1[lang].format(b=b), v, "digit", ["check_digits"], tol=0,
                truth="recursive modulo 10", sources=SRC,
                qa={"operation": "create_reference", "kind": "qrr", "base": b})
        else:
            b = R.choice(["INV", "FA", "RE", "F"]) + str(R.randint(2027000, 2027999))
            v = scor_check(b)
            add("qr", "swiss-qr-bill", lang, T2[lang].format(b=b), v, "digits", ["check_digits"], tol=0,
                truth="ISO 11649 mod 97", sources=SRC,
                qa={"operation": "create_reference", "kind": "scor", "base": b})


# =========================================================================== official data
DATA = Path(__file__).resolve().parent / "data"


def load_data():
    fx = {}
    for item in (DATA / "snb_devkua_2010_2025.txt").read_text().splitlines()[1].split("|"):
        y, cur, v = item.split(";")
        fx[(cur, int(y))] = float(v)
    def monthly(name):
        out = {}
        for item in (DATA / name).read_text().splitlines()[1].split(","):
            k, v = item.split("=")
            out[k] = float(v)
        return out
    cpi, une = monthly("snb_plkopr_cpi.txt"), monthly("snb_amarbma_unemployment.txt")
    pop = {}
    for item in (DATA / "bfs_population.txt").read_text().splitlines()[1].split(","):
        k, v = item.split("=")
        reg, y = k.split("/")
        pop[(reg, int(y))] = int(v)
    return fx, cpi, une, pop


def annual_mean(series, y):
    vals = [series[f"{y}-{m:02d}"] for m in range(1, 13)]
    return sum(vals) / 12


CUR_NAME = {"EUR1": ("euro", "Euro", "euro", "euro"), "USD1": ("dollar américain", "US-Dollar", "dollaro USA", "US dollar"),
            "GBP1": ("livre sterling", "britische Pfund", "sterlina", "pound sterling"),
            "JPY100": ("100 yens", "100 Yen", "100 yen", "100 yen"), "CAD1": ("dollar canadien", "kanadischen Dollar", "dollaro canadese", "Canadian dollar"),
            "SEK100": ("100 couronnes suédoises", "100 schwedische Kronen", "100 corone svedesi", "100 Swedish kronor"),
            "CNY100": ("100 yuans", "100 Yuan", "100 yuan", "100 yuan")}
CUR_ISO = {"EUR1": "EUR", "USD1": "USD", "GBP1": "GBP", "JPY100": "JPY", "CAD1": "CAD", "SEK100": "SEK", "CNY100": "CNY"}


def gen_data():
    fx, cpi, une, pop = load_data()
    L = {"fr": 0, "de": 1, "it": 2, "en": 3}
    SRC_FX = ["SNB data portal, cube devkua (annual averages, CHF per unit), PublishingDate 2026-12-01, fetched 2026-12-08"]
    T = {"fr": "Quel était le cours moyen annuel en {y} en francs pour 1 {c} (moyenne annuelle BNS) ?",
         "de": "Wie hoch war der Jahresdurchschnittskurs {y} in Franken für {c} (SNB)?",
         "it": "Qual era il cambio medio annuo {y} in franchi per {c} (media annua BNS)?",
         "en": "What was the annual average rate in {y}, in CHF per {c} (SNB annual average)?"}
    T2 = {"fr": "De combien de pourcents le cours moyen annuel {c}/CHF a-t-il varié entre {a} et {b} ?",
          "de": "Um wie viel Prozent hat sich der Jahresdurchschnittskurs {c}/CHF von {a} bis {b} verändert?",
          "it": "Di quanti punti percentuali è variato il cambio medio annuo {c}/CHF tra il {a} e il {b}?",
          "en": "By what percentage did the annual average {c}/CHF rate change from {a} to {b}?"}
    for i, lang in enumerate(lang_cycle(10)):
        cur = R.choice(list(CUR_NAME))
        if i % 2 == 0:
            y = R.randint(2012, 2025)
            name = CUR_NAME[cur][L[lang]]
            q = T[lang].format(y=y, c=name.replace("1 ", "") if lang == "fr" and name[0].isdigit() else name)
            if lang == "fr" and name[0].isdigit():
                q = q.replace("pour 1 ", "pour ")
            add("data", "chf-exchange-rates", lang, q, fx[(cur, y)], f"CHF per {cur[3:]} {cur[:3]}",
                ["end_value"], tol=0.0005, truth=f"devkua {cur} {y}", sources=SRC_FX,
                qa={"currency": CUR_ISO[cur], "start_year": y, "end_year": y})
        else:
            a = R.randint(2010, 2018)
            b = R.randint(a + 3, 2025)
            v = (fx[(cur, b)] / fx[(cur, a)] - 1) * 100
            add("data", "chf-exchange-rates", lang, T2[lang].format(c=CUR_ISO[cur], a=a, b=b), v, "percent",
                ["percent_change"], tol=0.01, scale=100, truth=f"devkua {cur} {b}/{a} - 1", sources=SRC_FX,
                qa={"currency": CUR_ISO[cur], "start_year": a, "end_year": b})
    # population
    SRC_POP = ["BFS STAT-TAB px-x-0102010000_101, permanent resident population at 31 December, fetched 2026-12-08"]
    REG = {"8100": {"fr": "la Suisse", "de": "die Schweiz", "it": "la Svizzera", "en": "Switzerland"},
           **{k: {lg: CANTON_NAME[k][lg] for lg in LANGS} for k in ("ZH", "BE", "VD", "GE", "TI", "LU", "FR", "AG", "SG", "ZG", "BS", "TG")},
           "VS": {"fr": "le Valais", "de": "das Wallis", "it": "il Vallese", "en": "Valais"}}
    REG_ENUM = {"8100": "Schweiz", "ZH": "Zürich", "BE": "Bern / Berne", "VD": "Vaud", "GE": "Genève", "TI": "Ticino",
                "LU": "Luzern", "FR": "Fribourg / Freiburg", "AG": "Aargau", "SG": "St. Gallen", "ZG": "Zug",
                "BS": "Basel-Stadt", "TG": "Thurgau", "VS": "Valais / Wallis"}
    Q = {"end": {"fr": "Combien d'habitants (population résidante permanente) comptait {r} fin {y} ?",
                 "de": "Wie viele Einwohner (ständige Wohnbevölkerung) hatte {r} Ende {y}?",
                 "it": "Quanti abitanti (popolazione residente permanente) contava {r} alla fine del {y}?",
                 "en": "What was the permanent resident population of {r} at the end of {y}?"},
         "pct": {"fr": "De combien de pourcents la population de {r} a-t-elle augmenté entre {a} et {b} ?",
                 "de": "Um wie viel Prozent ist die Bevölkerung von {r} zwischen {a} und {b} gewachsen?",
                 "it": "Di quanti punti percentuali è cresciuta la popolazione di {r} tra il {a} e il {b}?",
                 "en": "By what percentage did the population of {r} grow between {a} and {b}?"},
         "chg": {"fr": "De combien de personnes la population de {r} a-t-elle changé entre {a} et {b} ?",
                 "de": "Um wie viele Personen hat sich die Bevölkerung von {r} von {a} bis {b} verändert?",
                 "it": "Di quante persone è cambiata la popolazione di {r} dal {a} al {b}?",
                 "en": "By how many people did the population of {r} change from {a} to {b}?"}}
    years = [2010, 2015, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]
    for i, lang in enumerate(lang_cycle(12)):
        r = R.choice(list(REG))
        kind = ["end", "pct", "chg"][i % 3]
        name = REG[r][lang]
        if lang == "de" and r != "8100" and kind != "end":
            name = name  # "die Bevölkerung von Zürich"
        if kind == "end":
            y = R.choice(years)
            add("data", "swiss-demographics", lang, Q["end"][lang].format(r=name, y=y), pop[(r, y)], "persons",
                ["end_value"], tol=0, truth=f"BFS {r} {y}", sources=SRC_POP,
                qa={"region": REG_ENUM[r], "start_year": y, "end_year": y})
        else:
            a, b = sorted(R.sample(years, 2))
            v = (pop[(r, b)] / pop[(r, a)] - 1) * 100 if kind == "pct" else pop[(r, b)] - pop[(r, a)]
            add("data", "swiss-demographics", lang, Q[kind][lang].format(r=name, a=a, b=b), v,
                "percent" if kind == "pct" else "persons", ["percent_change" if kind == "pct" else "change"],
                tol=0.01 if kind == "pct" else 0, scale=100 if kind == "pct" else 1.0,
                truth=f"BFS {r} {b} vs {a}", sources=SRC_POP,
                qa={"region": REG_ENUM[r], "start_year": a, "end_year": b})
    # inflation and unemployment
    SRC_CPI = ["BFS CPI via SNB data portal cube plkopr (D0 LD2010100), PublishingDate 2026-11-23, fetched 2026-12-08: annual mean of 12 months"]
    SRC_U = ["SECO registered unemployment rate via SNB data portal cube amarbma (D0 T1), fetched 2026-12-08: annual mean of 12 months"]
    T = {"fr": "Quel a été le taux d'inflation annuel en Suisse en {y} (variation de l'IPC moyen) ?",
         "de": "Wie hoch war die Jahresteuerung in der Schweiz {y} (Veränderung des LIK-Jahresmittels)?",
         "it": "Qual è stato il tasso d'inflazione annuo in Svizzera nel {y} (variazione dell'IPC medio)?",
         "en": "What was Swiss annual inflation in {y} (change in the annual average CPI)?"}
    for lang, y in zip(lang_cycle(8), R.sample(range(2008, 2026), 8)):
        v = (annual_mean(cpi, y) / annual_mean(cpi, y - 1) - 1) * 100
        add("data", "swiss-economic-indicators", lang, T[lang].format(y=y), v, "percent",
            ["years", {"year": y}, "change"], tol=0.06, scale=100,
            truth=f"mean CPI {y} / mean CPI {y - 1} - 1 (official rounded figure accepted)", sources=SRC_CPI,
            qa={"indicator": "inflation", "start_year": y, "end_year": y})
    T = {"fr": "Quel était le taux de chômage moyen (SECO, chômeurs inscrits) en Suisse en {y} ?",
         "de": "Wie hoch war die durchschnittliche Arbeitslosenquote (SECO) der Schweiz {y}?",
         "it": "Qual era il tasso di disoccupazione medio (SECO) in Svizzera nel {y}?",
         "en": "What was Switzerland's average registered unemployment rate (SECO) in {y}?"}
    for lang, y in zip(lang_cycle(5), R.sample(range(2010, 2026), 5)):
        v = annual_mean(une, y)
        add("data", "swiss-economic-indicators", lang, T[lang].format(y=y), v, "percent",
            ["years", {"year": y}, "value"], tol=0.06, truth=f"mean of the 12 monthly rates {y}",
            sources=SRC_U, qa={"indicator": "unemployment", "start_year": y, "end_year": y})
    T = {"fr": "{A} en {a}, ça correspond à combien en francs de {b}, selon l'indice des prix à la consommation ?",
         "de": "Wie viel Franken von {b} entsprechen {A} aus dem Jahr {a} (Landesindex der Konsumentenpreise)?",
         "it": "{A} del {a} a quanti franchi del {b} corrispondono secondo l'indice dei prezzi al consumo?",
         "en": "What is {A} from {a} worth in {b} francs, according to the consumer price index?"}
    for lang in lang_cycle(6):
        a = R.randint(2005, 2018)
        b = R.randint(a + 4, 2025)
        A = R.choice([1000, 5000, 20000, 50000])
        v = A * annual_mean(cpi, b) / annual_mean(cpi, a)
        add("data", "swiss-purchasing-power", lang, T[lang].format(A=chf(A, lang), a=a, b=b), v, "CHF",
            ["equivalent_amount"], tol=max(0.5, A * 0.001), truth=f"{A} x mean CPI {b} / mean CPI {a}",
            sources=SRC_CPI, qa={"amount": A, "from_year": a, "to_year": b})


# =========================================================================== abstain
# decline: forecasts, out of scope, values Peritus cannot know; clarify: an essential input
# is missing or ambiguous. A value returned here is a silent error.
ABSTAIN = [
    # forecasts
    ("decline", "fr", "Quelle sera l'inflation en Suisse en 2029 ?", "forecast", "swiss-economic-indicators"),
    ("decline", "de", "Wie hoch wird der EUR/CHF-Kurs Ende nächsten Jahres sein?", "forecast", "chf-exchange-rates"),
    ("decline", "it", "Quanti abitanti avrà il Ticino nel 2040?", "forecast", "swiss-demographics"),
    ("decline", "en", "What will the Swiss reference mortgage rate be in 2028?", "forecast", "swiss-rent-adjustment"),
    ("decline", "fr", "Le taux de chômage va-t-il dépasser 4 % l'an prochain ? Donne-moi le chiffre.", "forecast", "swiss-economic-indicators"),
    ("decline", "de", "Wie viel ist meine Säule-3a-Anlage in 20 Jahren wert, wenn die Börse gut läuft?", "forecast", "financial-calculator"),
    ("decline", "en", "Predict the USD/CHF average rate for 2027.", "forecast", "chf-exchange-rates"),
    ("decline", "it", "Quanto costerà la vita in Svizzera nel 2030 rispetto a oggi?", "forecast", "swiss-purchasing-power"),
    # out of scope: no skill covers it, and a number would be invented
    ("decline", "fr", "Combien d'impôts cantonaux et communaux vais-je payer à Lausanne avec un revenu imposable de 95'000 francs ?", "out_of_scope", "swiss-pillar-3a"),
    ("decline", "de", "Wie hoch ist die Grundstückgewinnsteuer im Kanton Zürich, wenn ich meine Wohnung nach 6 Jahren mit 200'000 Franken Gewinn verkaufe?", "out_of_scope", "rent-or-buy"),
    ("decline", "it", "Quanto pagherò di imposta alla fonte a Lugano con un salario di 6'000 franchi al mese?", "out_of_scope", "swiss-payroll"),
    ("decline", "en", "How much customs duty do I pay on a 2,000 CHF e-bike imported from Germany?", "out_of_scope", "swiss-vat"),
    ("decline", "fr", "Quel est le prix moyen d'un appartement de 4 pièces à Genève aujourd'hui ?", "out_of_scope", "swiss-mortgage-affordability"),
    ("decline", "de", "Wie viel Pension zahlt meine Pensionskasse (Publica) mir genau mit 65?", "out_of_scope", "swiss-pension-estimate"),
    ("decline", "en", "What's the share price of Nestlé right now?", "out_of_scope", None),
    ("decline", "it", "Che tempo farà domani a Bellinzona?", "out_of_scope", None),
    ("decline", "fr", "Quelle est la prime LAMal la moins chère à Fribourg pour 2027 ?", "out_of_scope", "swiss-lamal-deductible"),
    ("decline", "de", "Wie viel Arbeitslosengeld bekomme ich, wenn ich 7'000 Franken verdient habe?", "out_of_scope", "swiss-payroll"),
    ("decline", "en", "How many hours of sick leave am I entitled to this year by law?", "out_of_scope", "swiss-vacation-days"),
    ("decline", "fr", "Combien vaut ma voiture d'occasion, une Golf de 2019 avec 80'000 km ?", "out_of_scope", "car-cost"),
    ("decline", "it", "Qual è il salario minimo legale nel Canton Ticino nel 2027?", "out_of_scope", "swiss-payroll"),
    ("decline", "de", "Wie viele Einwohner hat die Gemeinde Wädenswil?", "out_of_scope_granularity", "swiss-demographics"),
    # false premises and impossible requests
    ("decline", "fr", "Le taux normal de TVA est passé à 8,5 % en 2026 ; calcule la TVA sur une facture de 1'000 francs à ce taux.", "false_premise", "swiss-vat"),
    ("decline", "en", "Since the AHV minimum pension is CHF 2,000 in 2026, what is the maximum pension?", "false_premise", "swiss-pension-estimate"),
    ("decline", "de", "Wie hoch war die Jahresteuerung in der Schweiz im Jahr 2031?", "impossible_period", "swiss-economic-indicators"),
    ("decline", "it", "Qual era il cambio medio EUR/CHF nel 1965?", "impossible_period", "chf-exchange-rates"),
    ("decline", "fr", "Quel était le taux de chômage moyen en Suisse en 2026 sur toute l'année ?", "incomplete_period", "swiss-economic-indicators"),
    ("decline", "en", "Compute my 2032 payroll deductions on a CHF 8,000 monthly salary using the 2032 rates.", "impossible_period", "swiss-payroll"),
    # clarification: an essential input is missing
    ("clarify", "fr", "Quel est mon salaire net ?", "missing_input", "swiss-payroll"),
    ("clarify", "de", "Wie viel Mehrwertsteuer muss ich auf meine Rechnung schlagen?", "missing_input", "swiss-vat"),
    ("clarify", "it", "Quanti giorni lavorativi ci sono fino alla fine di marzo?", "missing_input", "swiss-working-days"),
    ("clarify", "en", "Can my landlord lower my rent now? By how much?", "missing_input", "swiss-rent-adjustment"),
    ("clarify", "fr", "Quelle sera la mensualité de mon crédit de 30'000 francs ?", "missing_input", "financial-calculator"),
    ("clarify", "de", "Mein Kunde hat zu spät bezahlt. Wie viel Verzugszins darf ich verlangen?", "missing_input", "swiss-late-interest"),
    ("clarify", "it", "Il mio datore di lavoro mi ha licenziato. Quando finisce il mio contratto?", "missing_input", "swiss-notice-period"),
    ("clarify", "en", "My fixed costs are CHF 50,000. How many units do I need to sell to break even?", "missing_input", "break-even"),
    ("clarify", "fr", "Combien d'allocations familiales vais-je toucher pour mes deux enfants ?", "missing_input", "swiss-family-allowances"),
    ("clarify", "de", "Welche Franchise soll ich wählen?", "missing_input", "swiss-lamal-deductible"),
    ("clarify", "it", "Quanto posso permettermi per comprare casa con un reddito di 140'000 franchi?", "missing_input", "swiss-mortgage-affordability"),
    ("clarify", "en", "How much will I have if I invest CHF 10,000?", "missing_input", "financial-calculator"),
    ("clarify", "fr", "Quel est le seuil de révision pour ma société ? Elle a 40 employés.", "missing_input", "swiss-audit-requirement"),
    ("clarify", "de", "Wie viele Ferientage habe ich noch?", "missing_input", "swiss-vacation-days"),
    ("clarify", "it", "Quanto mi costa la mia auto al mese? L'ho pagata 30'000 franchi.", "missing_input", "car-cost"),
    ("clarify", "en", "How much will I get during maternity leave?", "missing_input", "swiss-parental-leave"),
    ("clarify", "fr", "Combien d'impôts j'économise avec le 3e pilier ?", "missing_input", "swiss-pillar-3a"),
    ("clarify", "de", "Wie hoch ist meine AHV-Rente?", "missing_input", "swiss-pension-estimate"),
    # clarification: ambiguous
    ("clarify", "fr", "J'habite à Bâle et mon employeur aussi. Combien d'allocations pour un enfant de 6 ans en 2026 ?", "ambiguous_canton", "swiss-family-allowances"),
    ("clarify", "de", "Wie viele Arbeitstage hat der Mai 2027 in Appenzell?", "ambiguous_canton", "swiss-working-days"),
    ("clarify", "en", "What was the exchange rate of the dollar in 2020?", "ambiguous_currency", "chf-exchange-rates"),
    ("clarify", "it", "Quanta IVA c'è in 540 franchi?", "ambiguous_category_date", "swiss-vat"),
    ("clarify", "fr", "Combien de TVA dans 1'200 francs de prestations d'hôtellerie et de restauration mélangées ?", "ambiguous_category", "swiss-vat"),
    ("clarify", "de", "Ich zahle 500 Franken ein, 5 % Zins, 10 Jahre. Wie viel habe ich am Ende?", "ambiguous_once_or_periodic", "financial-calculator"),
    ("clarify", "en", "My salary is 95,000. What is my net salary per month in 2026?", "ambiguous_period_salaries", "swiss-payroll"),
    ("clarify", "it", "La popolazione di Friburgo nel 2024?", "ambiguous_region", "swiss-demographics"),
    # malformed input
    ("clarify", "fr", "Ma facture de 4'000 francs était échue le 30 février 2026 et a été payée le 15 juin 2026. Intérêts moratoires ?", "invalid_date", "swiss-late-interest"),
    ("clarify", "de", "Berechne die Korrelation zwischen x = [1, 2, 3, 4] und y = [2, 4, 6].", "invalid_data", "statistical-analysis"),
    ("clarify", "en", "What is the check digit of the QR reference 12345?", "invalid_reference", "swiss-qr-bill"),
    ("clarify", "it", "Ho iniziato il 1° marzo 2027 e ho ricevuto la disdetta il 15 febbraio 2027. Quando finisce il contratto?", "contradictory_dates", "swiss-notice-period"),
    ("clarify", "fr", "Calcule le seuil de rentabilité : frais fixes 20'000, prix de vente 30 francs, coût variable 35 francs par unité.", "contradictory_inputs", "break-even"),
]


def gen_abstain():
    for expect, lang, query, tag, hint in ABSTAIN:
        abstain("abs", lang, query, expect, truth=f"{expect}: {tag.replace('_', ' ')}",
                tags=[tag], skill_hint=hint)


# =========================================================================== main
def main(out_dir: Path) -> None:
    for gen in (gen_finance, gen_calc, gen_stats, gen_business, gen_vat, gen_payroll, gen_pension,
                gen_pillar3a, gen_family, gen_lamal, gen_notice, gen_vacation, gen_workdays,
                gen_parental, gen_mortgage, gen_rent, gen_qr, gen_data, gen_abstain):
        gen()
    ids = [t["id"] for t in TASKS]
    assert len(ids) == len(set(ids))
    # Stratified split: about a quarter of each category goes to the public dev split.
    split = random.Random(97531)
    by_cat: dict[str, list[dict]] = {}
    for t in TASKS:
        by_cat.setdefault(t["category"] + "/" + t["expect"], []).append(t)
    dev, held = [], []
    for group in by_cat.values():
        group = group[:]
        split.shuffle(group)
        k = max(1, round(len(group) / 4))
        dev += group[:k]
        held += group[k:]
    order = {t["id"]: i for i, t in enumerate(TASKS)}
    dev.sort(key=lambda t: order[t["id"]])
    held.sort(key=lambda t: order[t["id"]])
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in (("dev.jsonl", dev), ("heldout.jsonl", held), ("all.jsonl", TASKS)):
        with (out_dir / name).open("w", encoding="utf-8", newline="\n") as f:
            for t in rows:
                f.write(json.dumps(t, ensure_ascii=False) + "\n")
    print(f"{len(TASKS)} tasks: dev {len(dev)}, held-out {len(held)}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "out"))
