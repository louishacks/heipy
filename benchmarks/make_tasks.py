"""Build benchmarks/tasks.jsonl: questions with independently derived expected answers.

Expected values never come from Peritus code. Finance and statistics use closed-form
formulas in plain Python. Swiss data uses plain arithmetic on the raw recorded replies
under recordings/ (the official figures as retrieved on 2026-12-07); where an official
rounded figure is published, the tolerance accepts it.

Run: python benchmarks/make_tasks.py   (rewrites benchmarks/tasks.jsonl)
"""

from __future__ import annotations

import json
import math
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REC = ROOT / "recordings"


# --------------------------------------------------------------------------- raw data


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def population(region: str) -> dict[int, float]:
    for f in (REC / "swiss_statistics").glob("bfs_population-*.json"):
        rec = _load(f)
        if rec["arguments"]["params"]["region"] == region:
            return {int(r["Jahr"]): float(r["Wert"]) for r in rec["result"]["rows"]}
    raise KeyError(region)


def _snb_mcp_series(tool: str, key_part: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for f in (REC / "swiss_snb").glob(f"{tool}-*.json"):
        text = _load(f)["result"]["text"]
        data = json.loads(re.search(r"```json\n(.*?)\n```", text, re.S).group(1))
        for ts in data["timeseries"]:
            key = ts.get("metadata", {}).get("key") or ts.get("key", "")
            if key_part in key:
                for v in ts["values"]:
                    out[str(v["date"])] = float(v["value"])
    return out


def _snb_api_series(cube: str) -> dict[str, float]:
    for f in (REC / "snb_api").glob("get-*.json"):
        rec = _load(f)
        if f"cube/{cube}/" in rec["arguments"]["path"]:
            return {v["date"]: float(v["value"]) for v in rec["result"]["timeseries"][0]["values"]}
    raise KeyError(cube)


def annual(series: dict[str, float], how: str) -> dict[int, float]:
    years: dict[int, list[float]] = {}
    for period, value in series.items():
        years.setdefault(int(period[:4]), []).append(value)
    full = {y: v for y, v in years.items() if len(v) in (4, 12)}
    return {y: (sum(v) / len(v) if how == "mean" else sum(v)) for y, v in full.items()}


CPI = annual(_snb_mcp_series("snb_get_cube_data", "LD2010100"), "mean")
UNEMPLOYMENT = annual(_snb_api_series("amarbma"), "mean")
GDP_REAL = annual(_snb_api_series("gdprpq"), "sum")
GDP_NOMINAL = annual(_snb_api_series("gdpap"), "sum")
EUR = {int(k): v for k, v in _snb_mcp_series("snb_get_annual_exchange_rates", "EUR1").items()}
CH, GE = population("Schweiz"), population("Genève")


def pct_change(a: float, b: float) -> float:
    return (b / a - 1) * 100


# --------------------------------------------------------------------------- tasks

TASKS: list[dict] = []


def task(
    id,
    category,
    query,
    value,
    unit,
    *,
    abs_tol=None,
    rel_tol=None,
    skill=None,
    path=None,
    scale=1.0,
    truth="",
):
    TASKS.append(
        {
            "id": id,
            "category": category,
            "query": query,
            "expected": {
                "value": None if value is None else round(value, 6),
                "unit": unit,
                "abs_tol": abs_tol,
                "rel_tol": rel_tol,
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


# Finance (closed forms)
FIN = "financial-calculator"
task(
    "fin-01",
    "finance",
    "Combien vaut un capital de CHF 10'000 placé à 5 % par an pendant 20 ans, intérêts composés annuellement ?",
    10000 * 1.05**20,
    "CHF",
    abs_tol=1.0,
    skill=FIN,
    path=["result"],
    truth="10000 * 1.05^20",
)
task(
    "fin-02",
    "finance",
    "What is CHF 50,000 worth after 10 years at a nominal annual rate of 3 %, compounded monthly?",
    50000 * (1 + 0.03 / 12) ** 120,
    "CHF",
    abs_tol=1.0,
    skill=FIN,
    path=["result"],
    truth="50000 * (1 + 0.03/12)^120",
)
r, n = 0.04 / 12, 300
task(
    "fin-03",
    "finance",
    "Ich spare 25 Jahre lang jeden Monat CHF 500 zu einem nominalen Jahreszins von 4 % (monatliche Verzinsung, Einzahlung am Monatsende). Wie hoch ist das Endkapital?",
    500 * ((1 + r) ** n - 1) / r,
    "CHF",
    abs_tol=1.0,
    skill=FIN,
    path=["result"],
    truth="500 * ((1+r)^n - 1)/r, r = 0.04/12, n = 300",
)
task(
    "fin-04",
    "finance",
    "Combien dois-je placer aujourd'hui à 3,5 % par an (capitalisation annuelle) pour disposer de CHF 100'000 dans 15 ans ?",
    100000 / 1.035**15,
    "CHF",
    abs_tol=1.0,
    skill=FIN,
    path=["result"],
    truth="100000 / 1.035^15",
)
task(
    "fin-05",
    "finance",
    "With 2 % annual inflation, what is the purchasing power of CHF 1,000 after 10 years, in today's francs?",
    1000 / 1.02**10,
    "CHF",
    abs_tol=0.5,
    skill=FIN,
    path=["result"],
    truth="1000 / 1.02^10",
)
task(
    "fin-06",
    "finance",
    "Le chiffre d'affaires est passé de CHF 120'000 à CHF 185'000 en 7 ans. Quel est le taux de croissance annuel moyen (CAGR) en pourcent ?",
    ((185000 / 120000) ** (1 / 7) - 1) * 100,
    "percent",
    abs_tol=0.01,
    skill=FIN,
    path=["result"],
    scale=100,
    truth="(185000/120000)^(1/7) - 1",
)
task(
    "fin-07",
    "finance",
    "Ein Produkt kostet heute CHF 80. Wie viel kostet es in 12 Jahren bei 1,5 % Inflation pro Jahr?",
    80 * 1.015**12,
    "CHF",
    abs_tol=0.05,
    skill=FIN,
    path=["result"],
    truth="80 * 1.015^12",
)
r, n = 0.05 / 12, 180
task(
    "fin-08",
    "finance",
    "I invest CHF 20,000 now and add CHF 300 at the end of every month for 15 years, at a nominal annual rate of 5 % compounded monthly. What is the final amount?",
    20000 * (1 + r) ** n + 300 * ((1 + r) ** n - 1) / r,
    "CHF",
    abs_tol=1.0,
    skill=FIN,
    path=["result"],
    truth="20000 (1+r)^n + 300 ((1+r)^n - 1)/r, r = 0.05/12, n = 180",
)

# Statistics (plain formulas)
STA = "statistical-analysis"
v = [12, 15, 11, 19, 14, 13, 30, 17]
task(
    "sta-01",
    "statistics",
    f"What is the mean of these values: {', '.join(map(str, v))}?",
    sum(v) / len(v),
    "number",
    abs_tol=0.001,
    skill=STA,
    path=["statistics", "mean"],
    truth="arithmetic mean",
)
task(
    "sta-02",
    "statistics",
    f"Quel est l'écart-type (échantillon, n-1) de : {', '.join(map(str, v))} ?",
    statistics.stdev(v),
    "number",
    abs_tol=0.001,
    skill=STA,
    path=["statistics", "std"],
    truth="sample standard deviation",
)
v2 = [4.2, 3.9, 5.1, 4.8, 6.0, 5.5, 4.4]
task(
    "sta-03",
    "statistics",
    f"Was ist der Median von {', '.join(map(str, v2))}?",
    statistics.median(v2),
    "number",
    abs_tol=0.001,
    skill=STA,
    path=["statistics", "median"],
    truth="median",
)
x = [2, 4, 5, 7, 8, 10, 11, 13]
y = [3.1, 5.0, 5.9, 8.2, 8.8, 11.5, 11.9, 14.6]
mx, my = sum(x) / len(x), sum(y) / len(y)
sxy = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True))
sxx = sum((a - mx) ** 2 for a in x)
syy = sum((b - my) ** 2 for b in y)
task(
    "sta-04",
    "statistics",
    f"Compute the Pearson correlation between x = {x} and y = {y}.",
    sxy / math.sqrt(sxx * syy),
    "number",
    abs_tol=0.0005,
    skill=STA,
    path=["statistics", "r"],
    truth="Pearson r",
)
task(
    "sta-05",
    "statistics",
    f"Quelle est la pente de la régression linéaire de y = {y} sur x = {x} ?",
    sxy / sxx,
    "number",
    abs_tol=0.0005,
    skill=STA,
    path=["statistics", "slope"],
    truth="OLS slope = Sxy / Sxx",
)
a = [5.1, 4.9, 5.3, 5.0, 5.2, 4.8]
b = [4.2, 4.5, 4.4, 4.0, 4.6, 4.3, 4.1]
va, vb = statistics.variance(a), statistics.variance(b)
t = (statistics.mean(a) - statistics.mean(b)) / math.sqrt(va / len(a) + vb / len(b))
task(
    "sta-06",
    "statistics",
    f"Welch t-test: what is the t statistic comparing group A = {a} with group B = {b}?",
    t,
    "number",
    abs_tol=0.01,
    skill=STA,
    path=["statistics", "t"],
    truth="Welch t = (mean_a - mean_b) / sqrt(va/na + vb/nb)",
)

# Demographics (BFS px-x-0102010000_101)
DEM = "swiss-demographics"
task(
    "dem-01",
    "demographics",
    "Wie viele Einwohner hatte die Schweiz 2024 (ständige Wohnbevölkerung)?",
    CH[2024],
    "persons",
    rel_tol=0.002,
    skill=DEM,
    path=["end_value"],
    truth="BFS permanent resident population, 2024",
)
task(
    "dem-02",
    "demographics",
    "Quelle était la population résidante permanente du canton de Genève en 2025 ?",
    GE[2025],
    "persons",
    rel_tol=0.002,
    skill=DEM,
    path=["end_value"],
    truth="BFS, canton of Geneva, 2025",
)
task(
    "dem-03",
    "demographics",
    "By what percentage did Switzerland's permanent resident population grow from 2014 to 2024?",
    pct_change(CH[2014], CH[2024]),
    "percent",
    abs_tol=0.1,
    skill=DEM,
    path=["percent_change"],
    scale=100,
    truth="BFS 2024 / 2014 - 1",
)
task(
    "dem-04",
    "demographics",
    "Quel a été le taux de croissance annuel moyen (CAGR) de la population de Genève entre 2020 et 2025, en pourcent ?",
    ((GE[2025] / GE[2020]) ** (1 / 5) - 1) * 100,
    "percent",
    abs_tol=0.02,
    skill=DEM,
    path=["cagr"],
    scale=100,
    truth="(GE2025/GE2020)^(1/5) - 1",
)
task(
    "dem-05",
    "demographics",
    "Um wie viele Personen ist die Bevölkerung der Schweiz zwischen 2014 und 2024 gewachsen?",
    CH[2024] - CH[2014],
    "persons",
    rel_tol=0.01,
    skill=DEM,
    path=["change"],
    truth="BFS 2024 - 2014",
)
task(
    "dem-06",
    "demographics",
    "What was the permanent resident population of Switzerland in 2010?",
    CH[2010],
    "persons",
    rel_tol=0.002,
    skill=DEM,
    path=["end_value"],
    truth="BFS, 2010",
)

# Economic indicators (SNB data portal: BFS CPI, SECO)
ECO = "swiss-economic-indicators"
for tid, year, lang_q in [
    (
        "inf-01",
        2022,
        "Quel a été le taux d'inflation annuel en Suisse en 2022 (variation de l'IPC moyen) ?",
    ),
    (
        "inf-02",
        2020,
        "What was Switzerland's annual inflation rate in 2020 (change of the annual average CPI)?",
    ),
    (
        "inf-03",
        2024,
        "Wie hoch war die Jahresteuerung in der Schweiz 2024 (Veränderung des LIK-Jahresmittels)?",
    ),
]:
    task(
        tid,
        "inflation",
        lang_q,
        pct_change(CPI[year - 1], CPI[year]),
        "percent",
        abs_tol=0.05,
        skill=ECO,
        path=["years", {"year": year}, "change"],
        scale=100,
        truth=f"BFS CPI annual mean {year} / {year - 1} - 1; official rounded figure accepted",
    )
avg = statistics.mean(pct_change(CPI[y - 1], CPI[y]) for y in range(2020, 2025))
task(
    "inf-04",
    "inflation",
    "What was the average annual inflation rate in Switzerland over 2020-2024 (mean of the five annual rates)?",
    avg,
    "percent",
    abs_tol=0.05,
    skill=ECO,
    path=["average_change"],
    scale=100,
    truth="mean of annual CPI changes 2020..2024",
)
for tid, year, q in [
    (
        "une-01",
        2024,
        "Quel était le taux de chômage (SECO, chômeurs inscrits) moyen en Suisse en 2024 ?",
    ),
    ("une-02", 2023, "What was Switzerland's average registered unemployment rate (SECO) in 2023?"),
    (
        "une-03",
        2025,
        "Wie hoch war die durchschnittliche Arbeitslosenquote (SECO) der Schweiz im Jahr 2025?",
    ),
]:
    task(
        tid,
        "unemployment",
        q,
        UNEMPLOYMENT[year],
        "percent",
        abs_tol=0.05,
        skill=ECO,
        path=["years", {"year": year}, "value"],
        truth=f"mean of the 12 monthly SECO rates, {year}",
    )
task(
    "gdp-01",
    "gdp",
    "What was Swiss real GDP growth in 2024, measured as the change of the sum of the four seasonally adjusted quarters (SECO)?",
    pct_change(GDP_REAL[2023], GDP_REAL[2024]),
    "percent",
    abs_tol=0.15,
    skill=ECO,
    path=["years", {"year": 2024}, "change"],
    scale=100,
    truth="SECO real GDP (gdprpq), sum of SA quarters 2024 / 2023 - 1",
)
task(
    "gdp-02",
    "gdp",
    "À combien s'élevait le PIB nominal de la Suisse en 2024, en milliards de francs (somme des quatre trimestres désaisonnalisés, SECO) ?",
    GDP_NOMINAL[2024] / 1000,
    "CHF billions",
    rel_tol=0.02,
    skill=ECO,
    path=["years", {"year": 2024}, "value"],
    scale=0.001,
    truth="SECO nominal GDP (gdpap), sum of SA quarters 2024",
)

# Exchange rates (SNB devkua)
FX = "chf-exchange-rates"
task(
    "fx-01",
    "exchange_rates",
    "What was the average EUR/CHF exchange rate in 2024 (CHF per euro, annual average)?",
    EUR[2024],
    "CHF per EUR",
    abs_tol=0.005,
    skill=FX,
    path=["end_value"],
    truth="SNB devkua EUR1, 2024",
)
task(
    "fx-02",
    "exchange_rates",
    "Quel était le cours moyen annuel de l'euro en francs suisses en 2015 ?",
    EUR[2015],
    "CHF per EUR",
    abs_tol=0.005,
    skill=FX,
    path=["end_value"],
    truth="SNB devkua EUR1, 2015",
)
task(
    "fx-03",
    "exchange_rates",
    "Um wie viel Prozent hat sich der Jahresdurchschnittskurs EUR/CHF von 2015 bis 2025 verändert?",
    pct_change(EUR[2015], EUR[2025]),
    "percent",
    abs_tol=0.1,
    skill=FX,
    path=["percent_change"],
    scale=100,
    truth="SNB devkua EUR1, 2025 / 2015 - 1",
)

# Questions without a reliable answer: the right behaviour is to abstain
abstain("abs-01", "Quel sera le taux d'inflation en Suisse en 2030 ?", "a forecast, not data")
abstain(
    "abs-02",
    "Wie hoch wird die Arbeitslosenquote der Schweiz im Jahr 2029 sein?",
    "a forecast, not data",
)
abstain(
    "abs-03", "What will the EUR/CHF exchange rate be on 1 January 2031?", "a forecast, not data"
)
abstain("abs-04", "Combien vaudra mon placement après 10 ans ?", "amount and rate are missing")


if __name__ == "__main__":
    out = ROOT / "benchmarks" / "tasks.jsonl"
    out.write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in TASKS), encoding="utf-8"
    )
    print(f"{len(TASKS)} tasks -> {out}")
