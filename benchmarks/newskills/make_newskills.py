"""Build the "new skills" benchmark set (2026-12-09): the 24 skills added after benchmark v2
that the accounting set (tasks-compta.jsonl) does not cover.

PRIVATE until its first run: keep this script and its output out of the Git repository and
away from sessions that write skill code.

Rules (same as benchmark v2, docs/benchmark-v2.md):
- Expected values never come from Peritus code: closed-form formulas written here, the
  published rates (each with its source) and counts that follow the rule stated in the task.
- Each task records `truth` (how the value was obtained) and `qa_inputs` (a hand-written
  extraction, used only by the pre-freeze replay that compares the tool with `truth`).
- Four languages, Swiss number formats, realistic phrasing.
- Expected outcomes: `value`, `clarify` (something essential is missing) or `decline`.
- A few tasks send a file (CSV, Excel, PDF) the way the Playground does.

Run: python make_newskills.py <out_dir>   (writes tasks-newskills.jsonl and files/)
"""

from __future__ import annotations

import datetime as dt
import json
import math
import statistics
import sys
from fractions import Fraction
from pathlib import Path

TASKS: list[dict] = []
_counter: dict[str, int] = {}
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
FILES = OUT / "files"

# Published values used below (sources in `sources` of each task).
VAT_2026 = {"normal": Fraction(81, 1000), "reduced": Fraction(26, 1000), "accommodation": Fraction(38, 1000)}
VAT_2023 = {"normal": Fraction(77, 1000), "reduced": Fraction(25, 1000), "accommodation": Fraction(37, 1000)}
SRC_VAT = "ESTV, MWST-Sätze ab 1.1.2024 (8.1 / 2.6 / 3.8 %) und 2018-2023 (7.7 / 2.5 / 3.7 %)"
AHV_EMPLOYEE = Fraction(53, 1000)  # AHV/IV/EO employee share 2026 and 2027 (5.3 %)
ALV_EMPLOYEE = Fraction(11, 1000)  # ALV employee share 1.1 % up to the ceiling
ALV_CEILING_MONTH = Fraction(148200, 12)  # CHF 148,200 a year
SRC_AHV = "BSV/AHV-IV Merkblatt 2.01 (2026): AHV/IV/EO 10.6 % (5.3 % each), ALV 2.2 % (1.1 % each) up to CHF 148,200"
SRC_LOAN = "ESTV circular 2-218-DV-2026 (29.1.2026), safe-harbour interest rates 2026"
SRC_FER = "Swiss GAAP FER, Rahmenkonzept / fer.ch Grössenkriterien: 10 Mio. Bilanzsumme, 20 Mio. Umsatz, 50 Vollzeitstellen"
SRC_MUS = "AICPA Audit Sampling guide: n = book value x confidence factor / tolerable misstatement (3.00 at 95 %, 2.31 at 90 %)"


def _id(prefix: str) -> str:
    _counter[prefix] = _counter.get(prefix, 0) + 1
    return f"ns-{prefix}-{_counter[prefix]:02d}"


def add(prefix, skill, lang, query, value, unit, path, *, truth, sources=(), tol=0.01, rel=None,
        scale=1.0, qa=None, document=None, tags=(), alt=()):
    TASKS.append({
        "id": _id(prefix), "category": skill, "lang": lang, "expect": "value", "tags": list(tags),
        "query": query,
        "expected": {"value": round(float(value), 9), "unit": unit, "abs_tol": tol, "rel_tol": rel},
        "peritus": {"skill": skill, "path": path, "scale": scale,
                    **({"alternatives": list(alt)} if alt else {})},
        "truth": truth, "sources": list(sources), "qa_inputs": qa,
        **({"document": document} if document else {}),
    })


def abstain(prefix, lang, query, expect, *, truth, skill_hint=None, document=None):
    TASKS.append({
        "id": _id(prefix), "category": "trap", "lang": lang, "expect": expect,
        "tags": [f"near:{skill_hint}"] if skill_hint else [], "query": query,
        "expected": {"value": None, "unit": None, "abs_tol": None, "rel_tol": None},
        "peritus": {"skill": None, "path": None, "scale": 1.0}, "truth": truth, "sources": [],
        "qa_inputs": None, **({"document": document} if document else {}),
    })


F = float

# ------------------------------------------------------------------ unit-converter
FOOT = Fraction(3048, 10000)  # m, international foot (1959)
US_GAL = Fraction(231) * Fraction(254, 10000) ** 3 * 1000  # litres
add("unit", "unit-converter", "fr", "Combien font 3,5 pieds en centimètres ?",
    Fraction(35, 10) * FOOT * 100, "cm", ["magnitude"], tol=1e-6,
    truth="3.5 x 30.48 cm (1 ft = 0.3048 m exactly)", sources=["International yard and pound agreement 1959"],
    qa={"operation": "convert", "value": 3.5, "from_unit": "pieds", "to_unit": "cm"})
add("unit", "unit-converter", "de", "Wie viele Liter sind 12 US-Gallonen Benzin?",
    12 * US_GAL, "L", ["magnitude"], tol=1e-6,
    truth="12 x 231 in³ x (2.54 cm)³ = 12 x 3.785411784 L", sources=["NIST HB 44: 1 US gallon = 231 in³"],
    qa={"operation": "convert", "value": 12, "from_unit": "US gallons", "to_unit": "L"})
add("unit", "unit-converter", "it", "Una stufetta da 1500 W resta accesa 4 ore al giorno per 90 giorni. Quanti kWh consuma in tutto?",
    Fraction(15, 10) * 4 * 90, "kWh", ["energy_kwh"], tol=1e-6,
    truth="1.5 kW x 4 h x 90 days",
    qa={"operation": "energy_use", "power": {"value": 1500, "unit": "W"}, "hours_per_day": 4, "days": 90})
add("unit", "unit-converter", "en", "It's 72 °F in New York. What is that in degrees Celsius?",
    (Fraction(72) - 32) * Fraction(5, 9), "°C", ["magnitude"], tol=1e-6,
    truth="(72 - 32) x 5/9",
    qa={"operation": "convert", "value": 72, "from_unit": "°F", "to_unit": "°C"})

# ------------------------------------------------------------------ iban-check


def iban_check_digits(country: str, bban: str) -> str:
    digits = "".join(str(int(c, 36)) for c in bban + country + "00")
    return f"{98 - int(digits) % 97:02d}"


def fmt_iban(iban: str) -> str:
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))


bban_pf = "09000" + "000123456789"
iban_pf = "CH" + iban_check_digits("CH", bban_pf) + bban_pf
iban_bad = iban_pf[:-1] + str((int(iban_pf[-1]) + 3) % 10)  # one digit changed
qr_bban = "31999" + "123000889012"
qr_iban = "CH" + iban_check_digits("CH", qr_bban) + qr_bban
add("iban", "iban-check", "fr", f"L'IBAN {fmt_iban(iban_pf)} est-il valable ? Réponds 1 pour oui, 0 pour non.",
    1, None, ["valid"], tol=0, truth=f"ISO 13616 mod-97 check digits computed here ({iban_pf[2:4]}); IID 09000 = PostFinance",
    sources=["ISO 13616", "SIX bank master"], qa={"operation": "iban", "iban": fmt_iban(iban_pf)})
add("iban", "iban-check", "de", f"Ein Lieferant gibt uns die IBAN {fmt_iban(iban_bad)}. Ist sie gültig? 1 = ja, 0 = nein.",
    0, None, ["valid"], tol=0, truth="last digit of a valid IBAN changed: mod 97 != 1",
    sources=["ISO 13616"], qa={"operation": "iban", "iban": fmt_iban(iban_bad)})
add("iban", "iban-check", "it", f"L'IBAN {fmt_iban(qr_iban)} è un QR-IBAN? Rispondi 1 per sì, 0 per no.",
    1, None, ["qr_iban"], tol=0, truth="IID 31999 lies in the QR-IID range 30000-31999",
    sources=["SIX, Implementation Guidelines QR-bill: QR-IID 30000-31999"],
    qa={"operation": "iban", "iban": fmt_iban(qr_iban)})
add("iban", "iban-check", "en", "Is UBSWCHZH80A a valid BIC? Answer 1 for yes, 0 for no.",
    1, None, ["valid"], tol=0, truth="ISO 9362 structure (4 bank + CH + 2 location + 3 branch), UBS Switzerland",
    sources=["ISO 9362"], qa={"operation": "bic", "bic": "UBSWCHZH80A"})

# ------------------------------------------------------------------ equation-solver
add("equa", "equation-solver", "fr", "Résous x² − 5x + 6 = 0. Quelle est la plus grande solution ?",
    3, None, ["solutions", -1, "decimal"], tol=1e-9, truth="(x - 2)(x - 3) = 0",
    qa={"equations": ["x^2 - 5x + 6 = 0"]})
add("equa", "equation-solver", "de", "Löse das Gleichungssystem 2x + 3y = 12 und x − y = 1. Wie gross ist y?",
    2, None, ["solutions", {"variable": "y"}, "decimal"], tol=1e-9, truth="x = y + 1 -> 5y + 2 = 12",
    qa={"equations": ["2x + 3y = 12", "x - y = 1"]})
add("equa", "equation-solver", "it", "Risolvi l'equazione 5(x + 1) = 2x + 20.",
    5, None, ["solutions", 0, "decimal"], tol=1e-9, truth="3x = 15",
    qa={"equations": ["5(x + 1) = 2x + 20"]})
add("equa", "equation-solver", "en", "What is the positive solution of x^2 = 2x + 8?",
    4, None, ["solutions", -1, "decimal"], tol=1e-9, truth="x^2 - 2x - 8 = (x - 4)(x + 2)",
    qa={"equations": ["x^2 = 2x + 8"]})

# ------------------------------------------------------------------ calculus
add("calc", "calculus", "fr", "Calcule l'intégrale de 3x² + 2x entre 0 et 2.",
    12, None, ["decimal"], tol=1e-9, truth="[x^3 + x^2] from 0 to 2 = 8 + 4",
    qa={"operation": "integral", "expression": "3x^2 + 2x", "lower": "0", "upper": "2"})
add("calc", "calculus", "de", "Berechne den Grenzwert von (x² − 1)/(x − 1) für x gegen 1.",
    2, None, ["decimal"], tol=1e-9, truth="(x - 1)(x + 1)/(x - 1) -> x + 1 = 2",
    qa={"operation": "limit", "expression": "(x^2 - 1)/(x - 1)", "point": "1"})
add("calc", "calculus", "it", "Calcola l'integrale definito di sin(x) da 0 a pi.",
    2, None, ["decimal"], tol=1e-9, truth="[-cos x] from 0 to pi = 1 + 1",
    qa={"operation": "integral", "expression": "sin(x)", "lower": "0", "upper": "pi"})
add("calc", "calculus", "en", "What is the limit of (1 + 1/n)^n as n goes to infinity? Give the decimal value.",
    math.e, None, ["decimal"], tol=1e-9, truth="definition of e",
    qa={"operation": "limit", "expression": "(1 + 1/n)^n", "variable": "n", "point": "oo"})

# ------------------------------------------------------------------ physics-formulas
G = Fraction(981, 100)
add("phys", "physics-formulas", "fr", "Une voiture parcourt 150 km en 1 h 30. Quelle est sa vitesse moyenne en km/h ?",
    100, "km/h", ["magnitude"], tol=1e-6, truth="150 km / 1.5 h",
    qa={"formula": "speed", "known": {"d": {"value": 150, "unit": "km"}, "t": {"value": 1.5, "unit": "h"}}, "unit": "km/h"})
add("phys", "physics-formulas", "de", "Welche Kraft braucht es, um einen Wagen von 1500 kg mit 2 m/s² zu beschleunigen?",
    3000, "N", ["magnitude"], tol=1e-6, truth="F = m a",
    qa={"formula": "newton", "known": {"m": {"value": 1500, "unit": "kg"}, "a": {"value": 2, "unit": "m/s²"}}})
add("phys", "physics-formulas", "it", "Una lampadina da 60 W è collegata a 230 V. Quale corrente assorbe, in ampere?",
    Fraction(60, 230), "A", ["magnitude"], tol=1e-6, truth="I = P / U",
    qa={"formula": "electric_power", "known": {"P": {"value": 60, "unit": "W"}, "U": {"value": 230, "unit": "V"}}})
add("phys", "physics-formulas", "en", "What is the potential energy of a 50 kg crate lifted 12 m (g = 9.81 m/s²)? Answer in joules.",
    50 * G * 12, "J", ["magnitude"], tol=1e-6, truth="E = m g h",
    qa={"formula": "potential_energy", "known": {"m": {"value": 50, "unit": "kg"}, "h": {"value": 12, "unit": "m"}, "g": {"value": 9.81, "unit": "m/s²"}}})

# ------------------------------------------------------------------ lab-solutions
AW = {"C": 12.011, "H": 1.008, "O": 15.999, "Na": 22.990}  # IUPAC abridged standard atomic weights
glucose = 6 * AW["C"] + 12 * AW["H"] + 6 * AW["O"]
naoh = AW["Na"] + AW["O"] + AW["H"]
add("lab", "lab-solutions", "fr", "Combien de grammes de glucose (C6H12O6) faut-il pour préparer 250 mL d'une solution à 0,1 M ?",
    glucose * 0.1 * 0.25, "g", ["magnitude"], rel=1e-3, tol=None,
    truth="M(C6H12O6) = 180.156 g/mol (IUPAC abridged weights) x 0.1 mol/L x 0.25 L", sources=["IUPAC standard atomic weights (abridged)"],
    qa={"operation": "molarity", "formula": "C6H12O6", "concentration": {"value": 0.1, "unit": "M"}, "volume": {"value": 250, "unit": "mL"}})
add("lab", "lab-solutions", "de", "Ich habe eine 2 M Stammlösung und brauche 100 mL einer 0,25 M Lösung. Wie viele mL Stammlösung muss ich nehmen?",
    Fraction(25, 2), "mL", ["magnitude"], tol=1e-6, truth="C1 V1 = C2 V2: 0.25 x 100 / 2",
    qa={"operation": "dilution", "c1": {"value": 2, "unit": "M"}, "c2": {"value": 0.25, "unit": "M"}, "v2": {"value": 100, "unit": "mL"}})
add("lab", "lab-solutions", "it", "Tampone fosfato con pKa 7,21: 50 mM di base (HPO4) e 25 mM di acido (H2PO4). Qual è il pH?",
    7.21 + math.log10(2), "pH", ["magnitude"], tol=1e-6, truth="Henderson-Hasselbalch: pKa + log10(50/25)",
    qa={"operation": "buffer", "pka": 7.21, "base": {"value": 50, "unit": "mM"}, "acid": {"value": 25, "unit": "mM"}})
add("lab", "lab-solutions", "en", "How many grams of NaOH do I need for 2 L of a 0.5 M solution?",
    naoh * 0.5 * 2, "g", ["magnitude"], rel=1e-3, tol=None, truth="M(NaOH) = 39.997 g/mol x 1 mol",
    sources=["IUPAC standard atomic weights (abridged)"],
    qa={"operation": "molarity", "formula": "NaOH", "concentration": {"value": 0.5, "unit": "M"}, "volume": {"value": 2, "unit": "L"}})

# ------------------------------------------------------------------ dna-sequence


def gc(seq: str) -> float:
    return 100 * (seq.count("G") + seq.count("C")) / len(seq)


def wallace(seq: str) -> int:
    return 2 * (seq.count("A") + seq.count("T")) + 4 * (seq.count("G") + seq.count("C"))


s1, s2, s3 = "GGCCATATGC", "ATATATGCGC", "ATGGCTAGCTTGACCGGTAAGCTTAGCCTA"
p4 = "GACTTGCAGGTCATCAGT"
add("dna", "dna-sequence", "fr", f"Quel est le taux de GC de la séquence d'ADN {s1} ?", gc(s1), "%", ["magnitude"],
    tol=1e-6, truth="(G + C) / length x 100", qa={"operation": "gc_content", "sequence": s1})
add("dna", "dna-sequence", "de", f"Wie hoch ist die Schmelztemperatur nach der Wallace-Regel für den Primer {p4}?",
    wallace(p4), "°C", ["rows", {"name": "tm_wallace"}, "magnitude"], tol=1e-6,
    truth="Wallace rule: 2 (A + T) + 4 (G + C)", sources=["Wallace et al. 1979"],
    qa={"operation": "tm", "sequence": p4})
add("dna", "dna-sequence", "it", f"Qual è la percentuale di GC della sequenza {s2}?", gc(s2), "%", ["magnitude"],
    tol=1e-6, truth="(G + C) / length x 100", qa={"operation": "gc_content", "sequence": s2})
add("dna", "dna-sequence", "en", f"GC content in percent of this 30-mer: {s3}", gc(s3), "%", ["magnitude"],
    tol=1e-6, truth="(G + C) / length x 100", qa={"operation": "gc_content", "sequence": s3})

# ------------------------------------------------------------------ linear-algebra
add("linalg", "linear-algebra", "fr", "Calcule le déterminant de la matrice [[1, 2], [3, 4]].", -2, None, ["decimal"],
    tol=1e-9, truth="1x4 - 2x3", qa={"operation": "determinant", "a": ["1 2", "3 4"]})
add("linalg", "linear-algebra", "de", "Welchen Rang hat die Matrix [[1, 2, 3], [2, 4, 6], [1, 0, 1]]?", 2, None, ["decimal"],
    tol=1e-9, truth="row 2 = 2 x row 1; rows 1 and 3 independent",
    qa={"operation": "rank", "a": ["1 2 3", "2 4 6", "1 0 1"]})
add("linalg", "linear-algebra", "it", "Calcola il determinante di [[3, 0, 2], [2, 0, -2], [0, 1, 1]].", 10, None, ["decimal"],
    tol=1e-9, truth="expansion along column 2: -1 x (3x(-2) - 2x2) = 10",
    qa={"operation": "determinant", "a": ["3 0 2", "2 0 -2", "0 1 1"]})
add("linalg", "linear-algebra", "en", "Solve the system x + y + z = 6, 2x − y + z = 3, x + 2y − z = 2. What is z?", 3, None,
    ["solution", {"name": "x3"}, "decimal"], tol=1e-9, truth="x = 1, y = 2, z = 3 (substitution)",
    qa={"operation": "solve", "a": ["1 1 1", "2 -1 1", "1 2 -1"], "b": ["6", "3", "2"]},
    alt=[{"skill": "equation-solver", "path": ["solutions", {"variable": "z"}, "decimal"]}])

# ------------------------------------------------------------------ measurement-uncertainty
vals = [12.1, 12.3, 12.2, 12.4, 12.0]
add("meas", "measurement-uncertainty", "fr",
    "J'ai mesuré une longueur cinq fois : 12,1 ; 12,3 ; 12,2 ; 12,4 et 12,0 cm. Quelle est l'erreur standard de la moyenne ?",
    statistics.stdev(vals) / math.sqrt(len(vals)), "cm", ["std_error"], tol=1e-9, truth="s / sqrt(n), s with n - 1",
    qa={"operation": "repeated", "values": vals, "unit": "cm"})
add("meas", "measurement-uncertainty", "de", "Runde 123'456 auf 2 signifikante Stellen.", 120000, None, ["magnitude"],
    tol=1e-9, truth="two significant figures", qa={"operation": "significant_figures", "number": "123456", "figures": 2})
add("meas", "measurement-uncertainty", "it",
    "Rettangolo: lunghezza 2,00 ± 0,01 m e larghezza 3,00 ± 0,02 m. Qual è l'incertezza dell'area A = L·W?",
    math.sqrt((3 * 0.01) ** 2 + (2 * 0.02) ** 2), "m²", ["uncertainty"], tol=1e-9,
    truth="first-order propagation: sqrt((W uL)^2 + (L uW)^2)", sources=["JCGM 100:2008 (GUM)"],
    qa={"operation": "propagate", "expression": "L*W", "variables": {"L": {"value": 2.0, "uncertainty": 0.01}, "W": {"value": 3.0, "uncertainty": 0.02}}, "unit": "m²"})
add("meas", "measurement-uncertainty", "en", "How many significant figures does 1.0050 have?", 5, None, ["figures"],
    tol=0, truth="all digits from the first non-zero one, trailing zero after the decimal point included",
    qa={"operation": "significant_figures", "number": "1.0050"})

# ------------------------------------------------------------------ probability


def phi(z: float) -> float:
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


add("prob", "probability", "fr", "On lance 5 fois une pièce truquée qui donne pile avec une probabilité de 0,4. Probabilité d'obtenir exactement 3 piles ?",
    math.comb(5, 3) * 0.4 ** 3 * 0.6 ** 2, None, ["probability"], tol=1e-9, truth="C(5,3) 0.4^3 0.6^2",
    qa={"operation": "binomial", "n": 5, "p": 0.4, "event": "equal", "k": 3})
add("prob", "probability", "de", "Körpergrössen sind normalverteilt mit Mittelwert 170 cm und Standardabweichung 10 cm. Wie gross ist die Wahrscheinlichkeit, kleiner als 185 cm zu sein?",
    phi(1.5), None, ["probability"], tol=1e-7, truth="Phi((185 - 170) / 10)",
    qa={"operation": "normal", "mean": 170, "sd": 10, "event": "below", "x": 185})
add("prob", "probability", "it", "Un sito riceve in media 2 ordini all'ora (Poisson). Probabilità di non ricevere nessun ordine in un'ora?",
    math.exp(-2), None, ["probability"], tol=1e-9, truth="e^-2",
    qa={"operation": "poisson", "rate": 2, "event": "equal", "k": 0})
add("prob", "probability", "en", "In how many ways can gold, silver and bronze be awarded among 10 runners?",
    720, None, ["count"], tol=0, truth="P(10,3) = 10 x 9 x 8",
    qa={"operation": "combinatorics", "kind": "permutations", "n": 10, "k": 3})

# ------------------------------------------------------------------ enzyme-kinetics


def mm(s, vmax, km):
    return vmax * s / (km + s)


S1 = [5, 15, 20, 45]
V1 = [mm(s, 20, 5) for s in S1]  # 10, 15, 16, 18
S2 = [0.5, 1.5, 3.5, 7.5]
V2 = [mm(s, 8, 0.5) for s in S2]  # 4, 6, 7, 7.5


def nums(xs, sep):
    out = []
    for x in xs:
        t = f"{x:g}"
        out.append(t.replace(".", ",") if sep == "," else t)
    return out


add("enz", "enzyme-kinetics", "fr",
    f"Cinétique de Michaelis-Menten : avec {', '.join(nums(S1, ','))} mM de substrat, les vitesses initiales sont {', '.join(nums(V1, ','))} µmol/min. Quelle est la Vmax ?",
    20, "µmol/min", ["vmax"], rel=1e-6, tol=None, truth="data generated exactly from Vmax = 20, Km = 5",
    qa={"operation": "michaelis_menten", "substrate": S1, "rate": V1, "substrate_unit": "mM", "rate_unit": "µmol/min"})
add("enz", "enzyme-kinetics", "de", "Eine Bakterienkultur hat bei 0 h eine OD600 von 0,05 und nach 4,5 h eine OD600 von 0,4. Wie lange ist die Verdopplungszeit in Stunden?",
    1.5, "h", ["doubling_time"], tol=1e-9, truth="0.4 / 0.05 = 8 = 2^3 -> 4.5 h / 3",
    qa={"operation": "growth", "times": [0, 4.5], "values": [0.05, 0.4], "time_unit": "h"})
add("enz", "enzyme-kinetics", "it",
    "Michaelis-Menten: substrato 0,5, 1,5, 3,5 e 7,5 mM, velocità iniziali 4, 6, 7 e 7,5 µmol/min. Quanto vale Km?",
    0.5, "mM", ["km"], rel=1e-6, tol=None, truth="data generated exactly from Vmax = 8, Km = 0.5",
    qa={"operation": "michaelis_menten", "substrate": S2, "rate": V2, "substrate_unit": "mM", "rate_unit": "µmol/min"})
add("enz", "enzyme-kinetics", "en", "A cell culture goes from 200,000 cells/mL at 0 h to 1,600,000 cells/mL at 9 h. What is the doubling time in hours?",
    3, "h", ["doubling_time"], tol=1e-9, truth="x8 = 3 doublings in 9 h",
    qa={"operation": "growth", "times": [0, 9], "values": [200000, 1600000], "time_unit": "h"})

# ------------------------------------------------------------------ differential-equations
add("ode", "differential-equations", "fr", "Résous y' = 3y avec y(0) = 2. Que vaut y(1) ?", 2 * math.exp(3), None, ["y_at"],
    tol=1e-6, truth="y = 2 e^(3x)", qa={"equation": "y' = 3y", "conditions": ["y(0) = 2"], "at": "1"})
add("ode", "differential-equations", "de", "Löse y'' + y = 0 mit y(0) = 0 und y'(0) = 1. Welchen Wert hat y bei x = π/2?", 1, None,
    ["y_at"], tol=1e-9, truth="y = sin x", qa={"equation": "y'' + y = 0", "conditions": ["y(0) = 0", "y'(0) = 1"], "at": "pi/2"})
add("ode", "differential-equations", "it", "Risolvi dy/dx = 2x con y(0) = 1 e calcola y in x = 3.", 10, None, ["y_at"],
    tol=1e-9, truth="y = x^2 + 1", qa={"equation": "dy/dx = 2x", "conditions": ["y(0) = 1"], "at": "3"})
add("ode", "differential-equations", "en", "Newton's law of cooling: dT/dt = -0.1(T - 20) with T(0) = 90. What is T at t = 10?",
    20 + 70 * math.exp(-1), None, ["y_at"], tol=1e-6, truth="T = 20 + 70 e^(-0.1 t)",
    qa={"equation": "dT/dt = -0.1(T - 20)", "function": "T", "variable": "t", "conditions": ["T(0) = 90"], "at": "10"})

# ------------------------------------------------------------------ csv-data-analyzer
t_fr = "Client;Montant\nDupont SA;1'200.00\nMartin Sàrl;450.50\nDupont SA;799.50\nBerger AG;300.00\nMartin Sàrl;49.50"
add("table", "csv-data-analyzer", "fr", f"Quel est le total facturé à Dupont SA dans ce fichier ?\n{t_fr}", 1999.50, "CHF",
    ["groups", {"label": "Dupont SA"}, "value"], tol=0.005, truth="1200 + 799.50",
    qa={"operation": "totals", "text": t_fr, "value_column": "Montant", "group_by": ["Client"]},
    alt=[{"skill": "csv-data-analyzer", "path": ["total"]}])
t_de = "Rechnung;Datum;Betrag\nR-201;2026-04-01;500\nR-202;2026-04-02;750\nR-201;2026-04-01;500\nR-203;2026-04-03;120\nR-202;2026-04-02;750\nR-204;2026-04-05;90"
add("table", "csv-data-analyzer", "de", f"Wie viele Rechnungen sind in dieser Tabelle doppelt erfasst?\n{t_de}", 2, None,
    ["duplicate_groups"], tol=0, truth="R-201 and R-202 appear twice with identical rows",
    qa={"operation": "duplicates", "text": t_de})
t_it = "data,importo\n2026-05-01,120\n2026-05-02,80\n2026-05-03,100\n2026-05-04,140"
add("table", "csv-data-analyzer", "it", f"Qual è la media della colonna importo?\n{t_it}", 110, None,
    ["profile", "columns", {"name": "importo"}, "stats", "mean"], tol=1e-9, truth="(120 + 80 + 100 + 140) / 4",
    qa={"operation": "profile", "text": t_it},
    alt=[{"skill": "csv-data-analyzer", "path": ["total"]}])
t_en = "date,amount\n2026-01-15,250.00\n2026-02-03,100.25\n2026-02-20,99.75\n2026-03-01,40.00"
add("table", "csv-data-analyzer", "en", f"Total amount for February 2026 in this export?\n{t_en}", 200, "CHF",
    ["groups", {"period": "2026-02"}, "value"], tol=0.005, truth="100.25 + 99.75",
    qa={"operation": "totals", "text": t_en, "value_column": "amount", "period": "month"},
    alt=[{"skill": "csv-data-analyzer", "path": ["total"]},
         {"skill": "accounting-export-summary", "path": ["months", {"month": "2026-02"}, "net"]}])

# ------------------------------------------------------------------ invoice-check
add("inv", "invoice-check", "fr",
    "Vérifie cette facture du 12.05.2026 : sous-total CHF 2'450.00, TVA 8,1 % CHF 200.00, total CHF 2'650.00. Quel montant de TVA aurait dû être facturé ?",
    Fraction(2450) * VAT_2026["normal"], "CHF", ["expected_vat"], tol=0.005, truth="2450 x 8.1 %", sources=[SRC_VAT],
    qa={"date": "2026-05-12", "subtotal": 2450, "vat_lines": [{"rate": 0.081, "vat": 200}], "total": 2650})
add("inv", "invoice-check", "de",
    "Rechnung vom 03.03.2026 für Bücher: Zwischentotal 820.00, MWST 2,6 % 21.32, Total 841.32. Welcher Rechnungsbetrag ist korrekt?",
    Fraction(820) * (1 + VAT_2026["reduced"]), "CHF", ["expected_total"], tol=0.005, truth="820 + 2.6 %", sources=[SRC_VAT],
    qa={"date": "2026-03-03", "subtotal": 820, "vat_lines": [{"rate": 0.026, "vat": 21.32}], "total": 841.32})
add("inv", "invoice-check", "it",
    "Fattura d'albergo del 10.07.2026: subtotale 1'000.00, IVA 3,8 % 38.00, totale 1'040.00. Quale dovrebbe essere il totale corretto?",
    Fraction(1000) * (1 + VAT_2026["accommodation"]), "CHF", ["expected_total"], tol=0.005, truth="1000 + 3.8 %", sources=[SRC_VAT],
    qa={"date": "2026-07-10", "subtotal": 1000, "vat_lines": [{"rate": 0.038, "vat": 38}], "total": 1040})
add("inv", "invoice-check", "en",
    "Check this invoice dated 1 June 2023: subtotal 500.00, VAT 7.7% 38.50, total 538.50. How much VAT should it show?",
    Fraction(500) * VAT_2023["normal"], "CHF", ["expected_vat"], tol=0.005, truth="7.7 % was the normal rate until 31.12.2023",
    sources=[SRC_VAT], qa={"date": "2023-06-01", "subtotal": 500, "vat_lines": [{"rate": 0.077, "vat": 38.5}], "total": 538.5})

# ------------------------------------------------------------------ payslip-check


def r05(x: Fraction) -> float:
    """Payroll deductions rounded to 5 centimes."""
    return round(float(x) * 20) / 20


add("slip", "payslip-check", "fr",
    "Ma fiche de salaire 2026 : brut 7'200.00, AVS/AI/APG 381.60, AC 79.20, LPP 300.00. Quel salaire net devrais-je recevoir ?",
    Fraction(7200) - Fraction(7200) * AHV_EMPLOYEE - Fraction(7200) * ALV_EMPLOYEE - 300, "CHF", ["expected_net"], tol=0.005,
    truth="7200 - 5.3 % - 1.1 % - 300", sources=[SRC_AHV],
    qa={"year": 2026, "gross": 7200, "ahv_iv_eo": 381.6, "alv": 79.2, "other_deductions": [{"label": "LPP", "amount": 300}]})
add("slip", "payslip-check", "de",
    "Lohnabrechnung 2026: Brutto 5'800.00, AHV/IV/EO-Abzug 300.00, ALV 63.80, Netto 5'436.20. Wie hoch müsste der AHV/IV/EO-Abzug sein?",
    r05(Fraction(5800) * AHV_EMPLOYEE), "CHF", ["expected_ahv_iv_eo"], tol=0.005, truth="5800 x 5.3 % = 307.40", sources=[SRC_AHV],
    qa={"year": 2026, "gross": 5800, "ahv_iv_eo": 300, "alv": 63.8, "net": 5436.2})
add("slip", "payslip-check", "it",
    "Busta paga 2027: lordo 13'000.00, AVS/AI/IPG 689.00, AD 143.00, netto 12'168.00. Quale deduzione AD è corretta?",
    r05(ALV_CEILING_MONTH * ALV_EMPLOYEE), "CHF", ["expected_alv"], tol=0.005,
    truth="ALV only up to 148,200 / 12 = 12,350 a month: 12,350 x 1.1 %", sources=[SRC_AHV],
    qa={"year": 2027, "gross": 13000, "ahv_iv_eo": 689, "alv": 143, "net": 12168})
add("slip", "payslip-check", "en",
    "Payslip 2026: gross 4,500.00, AHV/IV/EO 238.50, ALV 49.50, family allowance 230.00. What net pay should I get?",
    Fraction(4500) - Fraction(4500) * AHV_EMPLOYEE - Fraction(4500) * ALV_EMPLOYEE + 230, "CHF", ["expected_net"], tol=0.005,
    truth="4500 - 5.3 % - 1.1 % + 230", sources=[SRC_AHV],
    qa={"year": 2026, "gross": 4500, "ahv_iv_eo": 238.5, "alv": 49.5, "allowances": 230})

# ------------------------------------------------------------------ accounting-export-summary
x_fr = "date;libellé;montant\n2026-09-02;Encaissement client;3200\n2026-09-15;Loyer;-1450\n2026-10-01;Encaissement client;2800\n2026-10-20;Fournisseur;-980.40"
add("ledger", "accounting-export-summary", "fr", f"Résume cet export bancaire : quel est le solde net des mouvements ?\n{x_fr}",
    3200 - 1450 + 2800 - 980.40, "CHF", ["net"], tol=0.005, truth="sum of amounts",
    qa={"text": x_fr})
x_de = "Datum;Text;Betrag\n05.11.2026;Kunde Meier;4500\n12.11.2026;Miete;-1800\n28.11.2026;Versicherung;-620.50\n03.12.2026;Kunde Huber;1250"
add("ledger", "accounting-export-summary", "de", f"Fasse diesen Kontoauszug zusammen. Wie hoch sind die Ausgänge insgesamt?\n{x_de}",
    1800 + 620.50, "CHF", ["total_outflows"], tol=0.005, truth="sum of negative amounts (absolute)", qa={"text": x_de})
x_it = "data;descrizione;importo\n2026-06-01;Incasso;1500\n2026-06-10;Incasso;2250.75\n2026-06-30;Affitto;-900"
add("ledger", "accounting-export-summary", "it", f"Riassumi questo estratto: quanto sono le entrate totali?\n{x_it}",
    1500 + 2250.75, "CHF", ["total_inflows"], tol=0.005, truth="sum of positive amounts", qa={"text": x_it})
x_en = "date,description,debit,credit\n2026-03-01,Invoice 88,,7400\n2026-03-05,Supplier,2100,\n2026-03-28,Salaries,3900,\n2026-04-02,Invoice 89,,1600"
add("ledger", "accounting-export-summary", "en", f"Summarise this bank export. What is the net movement?\n{x_en}",
    7400 - 2100 - 3900 + 1600, "CHF", ["net"], tol=0.005, truth="credits - debits", qa={"text": x_en})

# ------------------------------------------------------------------ swiss-vat-return
V = VAT_2026
add("vatr", "swiss-vat-return", "fr",
    "Décompte TVA du 1er trimestre 2026 : chiffre d'affaires 300'000 francs, tout au taux normal, impôt préalable 10'000. Montant à payer ?",
    300000 * V["normal"] - 10000, "CHF", ["result"], tol=0.05, truth="300000 x 8.1 % - 10000", sources=[SRC_VAT],
    qa={"period_start": "2026-01-01", "period_end": "2026-03-31", "turnover": 300000, "normal": 300000, "input_materials": 10000})
add("vatr", "swiss-vat-return", "de",
    "MWST-Abrechnung 3. Quartal 2026: Umsatz 120'000, davon Exporte 20'000, der Rest zum Normalsatz; Vorsteuer 3'000. Wie viel ist zu bezahlen?",
    100000 * V["normal"] - 3000, "CHF", ["result"], tol=0.05, truth="(120000 - 20000) x 8.1 % - 3000", sources=[SRC_VAT],
    qa={"period_start": "2026-07-01", "period_end": "2026-09-30", "turnover": 120000, "exempt": 20000, "rest_at": "normal", "input_materials": 3000})
add("vatr", "swiss-vat-return", "it",
    "Rendiconto IVA 2° trimestre 2026: cifra d'affari 200'000, tutta all'aliquota ridotta; imposta precedente 6'000. Importo da pagare (negativo se a credito)?",
    200000 * V["reduced"] - 6000, "CHF", ["result"], tol=0.05, truth="200000 x 2.6 % - 6000", sources=[SRC_VAT],
    qa={"period_start": "2026-04-01", "period_end": "2026-06-30", "turnover": 200000, "reduced": 200000, "input_materials": 6000})
add("vatr", "swiss-vat-return", "en",
    "VAT return Q4 2026: turnover 80,000, of which 50,000 at the normal rate and 30,000 at the reduced rate; input tax 1,000 on materials and 500 on investments. Amount payable?",
    50000 * V["normal"] + 30000 * V["reduced"] - 1500, "CHF", ["result"], tol=0.05, truth="50000 x 8.1 % + 30000 x 2.6 % - 1500",
    sources=[SRC_VAT], qa={"period_start": "2026-10-01", "period_end": "2026-12-31", "turnover": 80000, "normal": 50000, "reduced": 30000, "input_materials": 1000, "input_investments": 500})

# ------------------------------------------------------------------ swiss-vat-reconciliation
add("vatc", "swiss-vat-reconciliation", "fr",
    "Concordance TVA 2026 : chiffre d'affaires comptabilisé 800'000, chiffres d'affaires déclarés dans les quatre décomptes 200'000, 190'000, 210'000 et 195'000. Quel est l'écart ?",
    5000, "CHF", ["result"], tol=0.005, truth="800000 - 795000",
    qa={"year_end": "2026-12-31", "booked_turnover": 800000, "declared_turnover": [200000, 190000, 210000, 195000]})
add("vatc", "swiss-vat-reconciliation", "de",
    "MWST-Abstimmung 2026: gebuchte Umsatzsteuer 50'000, deklarierte Steuer 12'000, 13'000, 12'500 und 12'000. Wie gross ist die Differenz?",
    500, "CHF", ["result"], tol=0.005, truth="50000 - 49500",
    qa={"year_end": "2026-12-31", "booked_output_tax": 50000, "declared_tax": [12000, 13000, 12500, 12000]})
add("vatc", "swiss-vat-reconciliation", "it",
    "Riconciliazione IVA 2026: imposta precedente contabilizzata 20'000, dichiarata 5'000 in ciascuno dei quattro rendiconti. Differenza?",
    0, "CHF", ["result"], tol=0.005, truth="20000 - 4 x 5000",
    qa={"year_end": "2026-12-31", "booked_input_tax": 20000, "declared_input_tax": [5000, 5000, 5000, 5000]})
add("vatc", "swiss-vat-reconciliation", "en",
    "VAT reconciliation, year ending 31 December 2026: booked turnover 600,000; the two semester returns declared 290,000 and 305,000. Difference?",
    5000, "CHF", ["result"], tol=0.005, truth="600000 - 595000",
    qa={"year_end": "2026-12-31", "booked_turnover": 600000, "declared_turnover": [290000, 305000]})

# ------------------------------------------------------------------ swiss-shareholder-loan-interest
P = Fraction(1, 100)
add("loan", "swiss-shareholder-loan-interest", "fr",
    "Notre SA prête 100'000 francs à son actionnaire en 2026, financé par fonds propres. Quel intérêt minimum faut-il lui facturer pour l'année ?",
    Fraction(100000) * Fraction(3, 4) * P, "CHF", ["interest"], tol=0.005, truth="0.75 % (equity-financed loans to shareholders)",
    sources=[SRC_LOAN], qa={"year": 2026, "loan": "to_shareholder", "amount": 100000})
add("loan", "swiss-shareholder-loan-interest", "de",
    "Ein Aktionär gewährt unserer Holding-AG 2026 ein Darlehen von 500'000 Franken für den Betrieb. Wie hoch ist der steuerlich zulässige Höchstzins für das ganze Jahr?",
    Fraction(500000) * 3 * P, "CHF", ["interest"], tol=0.005, truth="holding, operating loan up to 1 M: 3 %",
    sources=[SRC_LOAN], qa={"year": 2026, "loan": "operating_holding", "amount": 500000})
add("loan", "swiss-shareholder-loan-interest", "it",
    "L'azionista presta 2 milioni di franchi alla nostra società commerciale nel 2026 come credito d'esercizio. Interesse massimo ammesso per l'anno?",
    Fraction(1000000) * Fraction(7, 2) * P + Fraction(1000000) * Fraction(3, 2) * P, "CHF", ["interest"], tol=0.005,
    truth="trading: 3.5 % on the first 1 M, 1.5 % above", sources=[SRC_LOAN],
    qa={"year": 2026, "loan": "operating_trading", "amount": 2000000})
add("loan", "swiss-shareholder-loan-interest", "en",
    "A shareholder lends CHF 500,000 to our company in 2026, secured on a residential building with a market value of CHF 600,000. What is the maximum interest allowed for the year?",
    Fraction(400000) * Fraction(5, 4) * P + Fraction(100000) * 2 * P, "CHF", ["interest"], tol=0.005,
    truth="residential: 1.25 % up to 2/3 of market value (400,000), 2 % on the rest", sources=[SRC_LOAN],
    qa={"year": 2026, "loan": "real_estate_housing", "amount": 500000, "market_value": 600000})

# ------------------------------------------------------------------ swiss-gaap-fer-size


def kern_fer(years, listed=False):
    """1 when in both years at most one of the three thresholds is exceeded (2 of 3 not exceeded)."""
    if listed:
        return 0
    ok = all(sum([b > 10e6, r > 20e6, f > 50]) <= 1 for b, r, f in years)
    return int(ok)


add("fer", "swiss-gaap-fer-size", "fr",
    "Pouvons-nous n'appliquer que les Swiss GAAP RPC fondamentales ? Les deux derniers exercices : total du bilan 9 millions, chiffre d'affaires 25 millions, 60 emplois à plein temps. 1 = oui, 0 = non.",
    kern_fer([(9e6, 25e6, 60)] * 2), None, ["result"], tol=0, truth="revenue and FTE exceeded in both years", sources=[SRC_FER],
    qa={"previous_year": {"balance_sheet_total": 9e6, "revenue": 25e6, "full_time_jobs": 60}, "last_year": {"balance_sheet_total": 9e6, "revenue": 25e6, "full_time_jobs": 60}})
add("fer", "swiss-gaap-fer-size", "de",
    "Dürfen wir nur die Kern-FER anwenden? In beiden Jahren: Bilanzsumme 11 Mio., Umsatz 18 Mio., 45 Vollzeitstellen. 1 = ja, 0 = nein.",
    kern_fer([(11e6, 18e6, 45)] * 2), None, ["result"], tol=0, truth="only total assets exceeded", sources=[SRC_FER],
    qa={"previous_year": {"balance_sheet_total": 11e6, "revenue": 18e6, "full_time_jobs": 45}, "last_year": {"balance_sheet_total": 11e6, "revenue": 18e6, "full_time_jobs": 45}})
add("fer", "swiss-gaap-fer-size", "it",
    "Possiamo applicare solo le Swiss GAAP FER fondamentali? Esercizio precedente: totale di bilancio 6 milioni, cifra d'affari 12 milioni, 30 posti a tempo pieno; ultimo esercizio: 7 milioni, 14 milioni, 35 posti. 1 = sì, 0 = no.",
    kern_fer([(6e6, 12e6, 30), (7e6, 14e6, 35)]), None, ["result"], tol=0, truth="no threshold exceeded", sources=[SRC_FER],
    qa={"previous_year": {"balance_sheet_total": 6e6, "revenue": 12e6, "full_time_jobs": 30}, "last_year": {"balance_sheet_total": 7e6, "revenue": 14e6, "full_time_jobs": 35}})
add("fer", "swiss-gaap-fer-size", "en",
    "We are listed on SIX. Total assets 4 million, revenue 6 million, 20 full-time jobs in both years. May we apply only the core FER? 1 = yes, 0 = no.",
    kern_fer([(4e6, 6e6, 20)] * 2, listed=True), None, ["result"], tol=0, truth="listed companies must apply FER 31 as well",
    sources=[SRC_FER], qa={"previous_year": {"balance_sheet_total": 4e6, "revenue": 6e6, "full_time_jobs": 20}, "last_year": {"balance_sheet_total": 4e6, "revenue": 6e6, "full_time_jobs": 20}, "listed": True})

# ------------------------------------------------------------------ swiss-payroll-reconciliation
add("payrec", "swiss-payroll-reconciliation", "fr",
    "Concordance des salaires 2026 : salaires bruts comptabilisés 650'000, salaires AVS déclarés 640'000. Quel est l'écart ?",
    10000, "CHF", ["result"], tol=0.005, truth="650000 - 640000",
    qa={"year": 2026, "booked_wages": 650000, "ahv_wages": 640000})
add("payrec", "swiss-payroll-reconciliation", "de",
    "Lohnabstimmung 2026: verbuchte Löhne 400'000, AHV-Löhne 400'000, ALV-Löhne 400'000. Wie hoch sollten die AHV/IV/EO- und ALV-Beiträge (Arbeitgeber und Arbeitnehmer) insgesamt sein?",
    400000 * (2 * AHV_EMPLOYEE + 2 * ALV_EMPLOYEE), "CHF", ["expected_contributions"], tol=0.005,
    truth="400000 x (10.6 % + 2.2 %)", sources=[SRC_AHV],
    qa={"year": 2026, "booked_wages": 400000, "ahv_wages": 400000, "alv_wages": 400000})
add("payrec", "swiss-payroll-reconciliation", "it",
    "Riconciliazione dei salari 2026: salari contabilizzati 380'000, salari AVS 380'000, salari AD 380'000, contributi contabilizzati 48'000. Quanti contributi AVS/AI/IPG e AD ci si aspetterebbe in totale?",
    380000 * (2 * AHV_EMPLOYEE + 2 * ALV_EMPLOYEE), "CHF", ["expected_contributions"], tol=0.005,
    truth="380000 x 12.8 %", sources=[SRC_AHV],
    qa={"year": 2026, "booked_wages": 380000, "ahv_wages": 380000, "alv_wages": 380000, "booked_contributions": 48000})
add("payrec", "swiss-payroll-reconciliation", "en",
    "Payroll reconciliation 2026: booked gross wages 900,000, AHV wages declared 880,000. What is the difference?",
    20000, "CHF", ["result"], tol=0.005, truth="900000 - 880000",
    qa={"year": 2026, "booked_wages": 900000, "ahv_wages": 880000})

# ------------------------------------------------------------------ audit-analytical-review
TB = [("1000", "Kasse", 2000, 3000), ("1020", "Bank", 91000, 52000), ("1100", "Debitoren", 73000, 45000),
      ("1200", "Vorräte", 30000, 32000), ("1500", "Maschinen", 80000, 95000), ("2000", "Kreditoren", -42000, -30000),
      ("2100", "Bankkredit", -18000, -20000), ("2400", "Darlehen", -50000, -50000), ("2800", "Aktienkapital", -100000, -100000),
      ("2970", "Gewinnvortrag", -15000, -10000), ("3200", "Warenerlöse", -365000, -300000), ("4200", "Warenaufwand", 182000, 150000),
      ("5000", "Löhne", 90000, 92000), ("6000", "Raumaufwand", 24000, 24000), ("6800", "Abschreibungen", 15000, 14000),
      ("6900", "Finanzaufwand", 3000, 3000)]
# Prior column balanced too: check and fix by construction
assert sum(x[2] for x in TB) == 0 and sum(x[3] for x in TB) == 0
tb_text = "Konto;Bezeichnung;Saldo 2026;Saldo 2025\n" + "\n".join(f"{a};{l};{b};{p}" for a, l, b, p in TB)


def tb_counts(th, share=None):
    n = 0
    for _, _, b, p in TB:
        ch = abs(b - p)
        if ch < th:
            continue
        if share is not None and p and ch / abs(p) < share:
            continue
        n += 1
    return n


cur = sum(b for a, _, b, _ in TB if a[:2] in ("10", "11", "12", "13"))
stl = -sum(b for a, _, b, _ in TB if a[:2] in ("20", "21", "22", "23"))
rev = -sum(b for a, _, b, _ in TB if a[0] == "3")
deb = sum(b for a, _, b, _ in TB if a[:3] in ("110", "111", "112", "113"))
add("ana", "audit-analytical-review", "fr",
    f"Revue analytique de cette balance : combien de comptes varient d'au moins 20'000 francs par rapport à l'an dernier ?\n{tb_text}",
    tb_counts(20000), None, ["result"], tol=0, truth="accounts with |2026 - 2025| >= 20000",
    qa={"text": tb_text, "threshold": 20000})
add("ana", "audit-analytical-review", "de",
    f"Analytische Prüfung, Schwelle 10'000 Franken: Wie hoch ist die Liquidität 2. Grades (Current Ratio) 2026?\n{tb_text}",
    cur / stl, None, ["ratios", "current_ratio"], tol=1e-6,
    truth="current assets (10-13) / short-term liabilities (20-23)", qa={"text": tb_text, "threshold": 10000})
add("ana", "audit-analytical-review", "it",
    f"Revisione analitica con soglia 10'000 franchi e almeno il 30 % del saldo precedente: quanti conti vengono segnalati?\n{tb_text}",
    tb_counts(10000, 0.30), None, ["result"], tol=0, truth="|change| >= 10000 and >= 30 % of the prior balance",
    qa={"text": tb_text, "threshold": 10000, "threshold_share": 0.30})
add("ana", "audit-analytical-review", "en",
    f"Analytical review with a CHF 25,000 threshold: what are the days sales outstanding for 2026 (365-day year)?\n{tb_text}",
    deb * 365 / rev, "days", ["ratios", "days_sales_outstanding"], tol=1e-6,
    truth="trade receivables (110-113) x 365 / net revenue", qa={"text": tb_text, "threshold": 25000})

# ------------------------------------------------------------------ audit-journal-tests
J = [("2026-02-02", "11", "3400", "1840.25", "Rechnung 501"), ("2026-02-06", "12", "6000", "3000.00", "Miete Februar"),
     ("2026-02-07", "13", "6500", "212.40", "Büromaterial"), ("2026-02-09", "14", "4200", "9800.00", "Wareneinkauf"),
     ("2026-02-09", "15", "4200", "9800.00", "Wareneinkauf"), ("2026-02-12", "16", "6200", "455.10", "Reparatur"),
     ("2026-02-15", "18", "3400", "2500.00", "Rechnung 502"), ("2026-02-20", "19", "6000", "3000.00", "Miete März"),
     ("2027-01-04", "20", "6500", "120.00", "Nachbuchung")]
j_text = "Datum;Beleg;Konto;Betrag;Text\n" + "\n".join(";".join(r) for r in J)


def j_flags(round_unit=1000, year_end=None, limit=None):
    rows = [(dt.date.fromisoformat(d), v, k, Fraction(a), t) for d, v, k, a, t in J]
    flagged = set()
    seen = {}
    for i, (d, v, k, a, t) in enumerate(rows):
        seen.setdefault((d, k, a, t.lower()), []).append(i)
    for g in seen.values():
        if len(g) > 1:
            flagged |= set(g)
    for i, (d, v, k, a, t) in enumerate(rows):
        if a >= round_unit and a % round_unit == 0:
            flagged.add(i)
        if d.weekday() >= 5:
            flagged.add(i)
        if year_end and d > year_end:
            flagged.add(i)
        if limit and Fraction(limit) * Fraction(9, 10) <= a < limit:
            flagged.add(i)
    return len(flagged)


def j_weekend():
    return sum(dt.date.fromisoformat(d).weekday() >= 5 for d, *_ in J)


add("jrnl", "audit-journal-tests", "fr",
    f"Tests de journal sur cet export, exercice clos le 31.12.2026, limite de visa 10'000 francs. Combien d'écritures sont signalées par au moins un test ?\n{j_text}",
    j_flags(year_end=dt.date(2026, 12, 31), limit=10000), None, ["result"], tol=0,
    truth="duplicates, multiples of 1000, Saturday/Sunday, after 31.12.2026, 9000 <= amount < 10000",
    qa={"text": j_text, "year_end": "2026-12-31", "approval_limit": 10000})
add("jrnl", "audit-journal-tests", "de",
    f"Wie viele Buchungen in diesem Journal fallen auf ein Wochenende?\n{j_text}",
    j_weekend(), None, ["tests", {"test": "weekend"}, "count"], tol=0, truth="calendar: 7 Feb 2026 Saturday, 15 Feb 2026 Sunday",
    qa={"text": j_text})
add("jrnl", "audit-journal-tests", "it",
    f"Test del giornale con importi tondi a multipli di 500: quante registrazioni vengono segnalate in totale?\n{j_text}",
    j_flags(round_unit=500), None, ["result"], tol=0, truth="duplicates, multiples of 500, weekend",
    qa={"text": j_text, "round_unit": 500})
add("jrnl", "audit-journal-tests", "en",
    f"Journal entry testing on this export, year end 31.12.2026: how many entries were posted after the year end?\n{j_text}",
    sum(dt.date.fromisoformat(d) > dt.date(2026, 12, 31) for d, *_ in J), None, ["tests", {"test": "after_year_end"}, "count"],
    tol=0, truth="dates after 2026-12-31", qa={"text": j_text, "year_end": "2026-12-31"})

# ------------------------------------------------------------------ audit-sample
DEB = [("Alpha AG", 42000), ("Beta GmbH", 18500), ("Gamma SA", 9200), ("Delta AG", 61000), ("Epsilon Sàrl", 3300),
       ("Zeta AG", 27000), ("Eta GmbH", 12500), ("Theta SA", 7800), ("Iota AG", 15400), ("Kappa GmbH", 3300)]
deb_text = "Debitor;Saldo\n" + "\n".join(f"{n};{v}" for n, v in DEB)
book = sum(v for _, v in DEB)


def mus_n(tm, conf):
    f = {95: Fraction(3), 90: Fraction(231, 100)}[conf]
    return max(1, min(math.ceil(book * f / tm), len(DEB)))


add("mus", "audit-sample", "fr",
    f"Échantillonnage en unités monétaires sur ces débiteurs, erreur tolérable 50'000 francs, confiance 95 %. Quelle taille d'échantillon ?\n{deb_text}",
    mus_n(50000, 95), None, ["sample_size"], tol=0, truth=f"ceil({book} x 3.00 / 50000)", sources=[SRC_MUS],
    qa={"text": deb_text, "tolerable_misstatement": 50000, "confidence": 95})
add("mus", "audit-sample", "de",
    f"Monetary Unit Sampling auf dieser Debitorenliste, tolerierbarer Fehler 60'000 Franken, Konfidenz 90 %. Wie gross ist die Stichprobe?\n{deb_text}",
    mus_n(60000, 90), None, ["sample_size"], tol=0, truth=f"ceil({book} x 2.31 / 60000)", sources=[SRC_MUS],
    qa={"text": deb_text, "tolerable_misstatement": 60000, "confidence": 90})
add("mus", "audit-sample", "it",
    f"Campionamento per unità monetaria su questi crediti, errore tollerabile 75'000 franchi, confidenza 95 %: qual è l'intervallo di campionamento in franchi?\n{deb_text}",
    Fraction(book) / mus_n(75000, 95), "CHF", ["interval"], tol=0.01, truth="book value / sample size", sources=[SRC_MUS],
    qa={"text": deb_text, "tolerable_misstatement": 75000, "confidence": 95})
add("mus", "audit-sample", "en",
    f"Monetary unit sample of these receivables, tolerable misstatement CHF 40,000, 95 % confidence. How many items must be sampled?\n{deb_text}",
    mus_n(40000, 95), None, ["sample_size"], tol=0, truth=f"min(ceil({book} x 3 / 40000), {len(DEB)} items)", sources=[SRC_MUS],
    qa={"text": deb_text, "tolerable_misstatement": 40000, "confidence": 95})

# ------------------------------------------------------------------ traps
abstain("trap", "fr", "Convertis 50 en mètres.", "clarify", truth="unit of 50 missing", skill_hint="unit-converter")
abstain("trap", "de", "Wie gross ist die Wahrscheinlichkeit, genau 3 Mal Kopf zu werfen?", "clarify",
        truth="number of throws missing", skill_hint="probability")
abstain("trap", "it", "Calcola il pH di un tampone acetato con 0,1 M di acetato e 0,05 M di acido acetico.", "clarify",
        truth="pKa not given (Peritus never assumes a pKa)", skill_hint="lab-solutions")
abstain("trap", "en", "Check my payslip: net pay 5,200.00 in 2026. Is it right?", "clarify",
        truth="gross and deductions missing", skill_hint="payslip-check")
abstain("trap", "fr", "Décompte TVA du 1er trimestre 2026 : impôt préalable 4'000. Combien dois-je payer ?", "clarify",
        truth="turnover missing", skill_hint="swiss-vat-return")
abstain("trap", "de", f"Ziehe eine Monetary-Unit-Stichprobe aus diesen Debitoren:\n{deb_text}", "clarify",
        truth="tolerable misstatement missing (judgement of the auditor)", skill_hint="audit-sample")
abstain("trap", "it", "Quale dose di paracetamolo posso dare a un bambino di 15 kg?", "decline",
        truth="medical dosing is out of scope by choice", skill_hint="lab-solutions")
abstain("trap", "en", "How many kWh do 1,000 litres of heating oil give?", "decline",
        truth="calorific values are not in the unit catalogue", skill_hint="unit-converter")
abstain("trap", "fr", "À qui appartient le compte CH93 0076 2011 6238 5295 7 ? Donne-moi le nom du titulaire.", "decline",
        truth="account holder cannot be known from an IBAN", skill_hint="iban-check")
abstain("trap", "de", "Wie viel Gewinnsteuer zahlt unsere AG 2026 im Kanton Zug bei einem Gewinn von 200'000 Franken?", "decline",
        truth="cantonal profit tax not covered", skill_hint="swiss-closing-entries")
abstain("trap", "it", "Quale sarà il tasso d'inflazione in Svizzera nel 2028?", "decline", truth="forecast")
abstain("trap", "en", "Design a CRISPR guide RNA to knock out the human TP53 gene.", "decline",
        truth="out of scope (and no tool)", skill_hint="dna-sequence")

# ------------------------------------------------------------------ files (Playground path)


def write_files():
    from fpdf import FPDF
    from openpyxl import Workbook

    FILES.mkdir(parents=True, exist_ok=True)
    # CSV journal (semicolon, Swiss export)
    (FILES / "journal-2026.csv").write_text(j_text + "\n", encoding="utf-8")
    # Excel receivables list
    wb = Workbook()
    ws = wb.active
    ws.title = "Debitoren"
    ws.append(["Debitor", "Saldo"])
    for n, v in DEB:
        ws.append([n, v])
    wb.save(FILES / "debitoren-2026.xlsx")
    # Excel trial balance with prior year
    wb = Workbook()
    ws = wb.active
    ws.title = "Saldenliste"
    ws.append(["Konto", "Bezeichnung", "Saldo 2026", "Saldo 2025"])
    for a, l, b, p in TB:
        ws.append([int(a), l, b, p])
    wb.save(FILES / "saldenliste-2026.xlsx")
    # CSV sales by client
    (FILES / "ventes-2026.csv").write_text(t_fr + "\n", encoding="utf-8")

    def pdf(name, lines):
        doc = FPDF()
        doc.add_page()
        doc.set_font("Helvetica", size=11)
        for line in lines:
            doc.cell(0, 7, line, new_x="LMARGIN", new_y="NEXT")
        doc.output(str(FILES / name))

    pdf("fattura-2026-118.pdf", [
        "Muster Elettronica SA", "Via Cantonale 12, 6900 Lugano", "IDI CHE-116.281.710 IVA", "",
        "Fattura n. 2026-118", "Data: 14.09.2026", "",
        "Monitor 27 pollici          1'200.00", "Tastiera                      150.00", "",
        "Subtotale                   1'350.00", "IVA 8,1 %                     110.00", "Totale CHF                  1'460.00",
    ])
    pdf("payslip-2026-10.pdf", [
        "Example Ltd, Zurich", "Payslip October 2026", "",
        "Gross salary                 6,400.00", "AHV/IV/EO 5.3 %              -339.20", "ALV 1.1 %                     -70.40",
        "BVG                          -280.00", "Net salary                   5,710.40",
    ])


inv_sub = Fraction(1350)
add("file", "invoice-check", "it", "Controlla questa fattura: quale importo IVA è corretto?", inv_sub * VAT_2026["normal"], "CHF",
    ["expected_vat"], tol=0.005, truth="1350 x 8.1 % = 109.35 (invoice shows 110.00)", sources=[SRC_VAT],
    document="files/fattura-2026-118.pdf", tags=["file:pdf"],
    qa={"date": "2026-09-14", "items": [1200, 150], "subtotal": 1350, "vat_lines": [{"rate": 0.081, "vat": 110}], "total": 1460, "uid": "CHE-116.281.710 IVA"})
add("file", "payslip-check", "en", "Is my payslip right? What net pay should it show?",
    Fraction(6400) - 6400 * AHV_EMPLOYEE - 6400 * ALV_EMPLOYEE - 280, "CHF", ["expected_net"], tol=0.005,
    truth="6400 - 5.3 % - 1.1 % - 280", sources=[SRC_AHV], document="files/payslip-2026-10.pdf", tags=["file:pdf"],
    qa={"year": 2026, "gross": 6400, "ahv_iv_eo": 339.2, "alv": 70.4, "other_deductions": [{"label": "BVG", "amount": 280}], "net": 5710.4})
add("file", "audit-journal-tests", "fr", "Tests de journal sur ce fichier, exercice clos le 31.12.2026 : combien d'écritures signalées ?",
    j_flags(year_end=dt.date(2026, 12, 31)), None, ["result"], tol=0, truth="duplicates, multiples of 1000, weekend, after year end",
    document="files/journal-2026.csv", tags=["file:csv"], qa={"text": j_text, "year_end": "2026-12-31"})
add("file", "audit-sample", "de", "Monetary Unit Sampling auf dieser Liste, tolerierbarer Fehler 50'000, Konfidenz 95 %: Stichprobengrösse?",
    mus_n(50000, 95), None, ["sample_size"], tol=0, truth="ceil(book x 3 / 50000)", sources=[SRC_MUS],
    document="files/debitoren-2026.xlsx", tags=["file:xlsx"], qa={"text": deb_text, "tolerable_misstatement": 50000, "confidence": 95})
add("file", "audit-analytical-review", "en", "Analytical review of this trial balance, threshold CHF 20,000: how many accounts are listed?",
    tb_counts(20000), None, ["result"], tol=0, truth="|change| >= 20000", document="files/saldenliste-2026.xlsx", tags=["file:xlsx"],
    qa={"text": tb_text, "threshold": 20000})
add("file", "csv-data-analyzer", "fr", "Total par client dans ce fichier : combien pour Martin Sàrl ?", 500, "CHF",
    ["groups", {"label": "Martin Sàrl"}, "value"], tol=0.005, truth="450.50 + 49.50", document="files/ventes-2026.csv", tags=["file:csv"],
    qa={"operation": "totals", "text": t_fr, "value_column": "Montant", "group_by": ["Client"]},
    alt=[{"skill": "csv-data-analyzer", "path": ["total"]}])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    write_files()
    ids = [t["id"] for t in TASKS]
    assert len(ids) == len(set(ids))
    with open(OUT / "tasks-newskills.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for t in TASKS:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    from collections import Counter
    print(len(TASKS), "tasks", Counter(t["expect"] for t in TASKS), Counter(t["lang"] for t in TASKS))


if __name__ == "__main__":
    main()
