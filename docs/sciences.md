# Sciences: mathematics, physics, biology and biotech

Plan and status of the Sciences category, started 2026-12-08. Audience: pupils,
apprentices, university students and researchers who need a calculation they can trust
and show in a lab report, not a chat answer.

The rules are the same as for every Peritus skill: the model picks the skill and copies
the values of the request into a form; Python computes; a second, independent
computation checks the result; the model explains with the numbers it was given. No
model-generated code runs, and SymPy never reads text (see [symbolic-maths.md](symbolic-maths.md)).

## What students and researchers ask for

| Who | Typical request | What goes wrong without a tool |
|---|---|---|
| Biology / biotech student | "How many grams of NaCl for 500 mL of 0.15 M?" | Molar mass misread, mL/L slip |
| Lab technician | "Dilute a 10x stock to 1x in 50 mL", "PCR mix for 12 reactions + 10 %" | Arithmetic over many components |
| Molecular biology | GC content, reverse complement, translation, primer Tm, oligo molecular weight | Frame and strand mistakes, invented Tm |
| Physics student | Lab report with uncertainties: mean ± standard error, propagation | Wrong partial derivatives, rounding |
| Maths student | Determinant, inverse, rank, solving Ax = b, eigenvalues | Arithmetic with fractions |
| Any science | Binomial, Poisson and normal probabilities, combinatorics | Wrong tail, continuity mistakes |
| Biochemistry | Michaelis-Menten Km and Vmax from measurements, doubling time | Lineweaver-Burk bias, log mistakes |

## Plan

Primitives first, then skills built on them, then the more complex ones. Each lot is
one pull request with tests, fr/de/it translations, an end-to-end case in four languages,
and shortlist keywords so routing stays at 100 %.

### Lot 1: primitives and base skills

| Primitive (tool) | Skill | Operations | Independent check |
|---|---|---|---|
| `chem.molar_mass` (chemical formula parser, IUPAC standard atomic weights) | `lab-solutions` | molar mass, molarity (mass, volume or concentration), dilution C1V1 = C2V2, serial dilution, buffer (Henderson-Hasselbalch), PCR or master mix, nucleic acid concentration from A260 | Element counts summed again; every equation put back with exact fractions |
| `bio.sequence` (DNA, RNA, protein; IUPAC codes; standard genetic code) | `dna-sequence` | GC content, reverse complement, transcription, translation (three frames), molecular weight (from residue formulas and atomic weights), Tm (Wallace, GC formula, nearest-neighbour SantaLucia 1998) | Recount from the sequence; reverse complement of the reverse complement; residue masses recomputed from element counts |
| `linalg.*` (exact fractions, Gauss-Jordan) | `linear-algebra` | determinant, inverse, rank, solve Ax = b (unique, none or infinitely many), reduced row echelon form, eigenvalues (SymPy in the worker) | A·A⁻¹ = I, A·x = b, determinant by a second method, characteristic polynomial at each eigenvalue |
| `measure.*` | `measurement-uncertainty` | significant figures, repeated measurements (mean, standard deviation, standard error, Student t interval), propagation of uncertainty through a formula (first order) | Recomputed with fractions; partial derivatives checked numerically with mpmath |

### Lot 2: more complex skills

| Skill | Operations | Notes |
|---|---|---|
| `probability` | binomial, Poisson, normal probabilities and quantiles, combinatorics (factorial, combinations, permutations) | SciPy computes; exact fractions or mpmath check |
| `enzyme-kinetics` and growth | Michaelis-Menten Km, Vmax (non-linear least squares, with the Lineweaver-Burk estimate shown for comparison), doubling time and growth rate | Fit residuals and refit from a different start |
| `physics-formulas` (more formulas) | ideal gas, waves, photon energy, momentum, gravitation, Coulomb, centripetal acceleration, charge | Exact SI 2019 constants (h, c, e, k_B, N_A) and CODATA 2018 G |

### Later, if the first lots work

Done in lot 3: ordinary differential equations, Student t and chi-square
distributions. Still open: hypothesis tests on raw data beyond `statistical-analysis` (chi-square, paired t, ANOVA), open reading frames and
restriction sites, Beer-Lambert with extinction coefficients.

## Out of scope

- Medical or dosing calculations (doses, infusion rates, clinical scores): health risk.
- Buffer pKa values chosen by Peritus: the user gives the pKa, because it depends on
  temperature and ionic strength and published values differ.
- Sequence alignment, BLAST and database lookups (no deterministic local answer, or
  data that needs a network service).

## Licences and data

- Atomic weights: IUPAC CIAAW standard atomic weights (abridged or conventional values),
  facts not protected by copyright. Elements without a standard atomic weight are refused.
- Genetic code: NCBI translation table 1 (standard code).
- Nearest-neighbour parameters: SantaLucia, PNAS 95 (1998) 1460, table 1 (published
  values, cited).
- No new runtime dependency: SymPy, SciPy and NumPy are already used. Biopython
  (Biopython licence, BSD-like) and `periodictable` (public domain) were used only offline
  to cross-check values while writing the tests; they are not dependencies.

## Routing

Each new skill has `routing.require` terms in its `skill.yaml`: it is offered only when the
request names its subject (a matrix, a sequence, a dilution, an uncertainty). Words such
as "prime" (insurance premium), "taux", "fonds propres", "Eigenkapital", "chiffre
d'affaires" or "Vollzeitstellen" would otherwise have matched them. Replayed on the 665
committed benchmark and end-to-end requests, no request's reference skill moved down the
shortlist, and a science skill entered the five candidates of only two unrelated
requests before `linear-algebra` excluded income words ("reddito medio determinante").
A mean or a standard deviation alone stays with `statistical-analysis`.

A fix found on the way: `peritus.normalize` read "0,002" as 2 (comma thousands). A number
starting with "0," is now always a decimal.

## Cross-checks

Values in `tests/test_sciences.py` are worked out by hand, or come from an independent
program run offline: Biopython 1.88 for primer Tm (`Tm_NN` with the same table and salt
correction: identical to 1e-6 °C), translations in six frames and the protein extinction
coefficient; `periodictable` 2.1 for the atomic weights (all within 0.02 %). The protein
molecular weight differs from Biopython's by 0.12 g/mol on a 7.7 kDa protein, because
Biopython uses other atomic weights.

## Status

- 2026-12-08: plan written; lot 1 done (4 skills, 5 primitives).
- 2026-12-09: lot 2 done: `probability`, `enzyme-kinetics`, 11 more physics formulas
  (26 in all). Student t probabilities stay with `statistical-analysis` for now. The
  shortlist replay of every benchmark and e2e request shows no request ranked lower than
  on main; two keyword changes were needed ("Km" matched kilometres, "quantità" pulled
  physics into a VAT question).
- 2026-12-09: lot 3: Student t and chi-square distributions in `probability`, and
  `differential-equations` (order 1 to 3, initial conditions, characteristic equation,
  logistic growth). "Student" alone matched "studente" in a family-allowance question:
  the require terms name the distribution ("loi de Student", "t di Student").
