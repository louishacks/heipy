---
name: measurement-uncertainty
description: Measurement uncertainty for lab reports - significant figures (count or round), mean ± standard error and Student t confidence interval of repeated measurements, and propagation of uncertainty through any formula (partial derivatives, GUM first order) with the share of each input. Use for physics, chemistry and biology practicals and lab reports.
license: Apache-2.0
metadata:
  title: Measurement Uncertainty
  version: "0.1.0"
  category: physics
  level: workflow
  keywords: "incertitude incertitudes propagation des incertitudes erreur standard mesures répétées intervalle de confiance Student significatifs arrondir rapport de laboratoire travaux pratiques dérivées partielles, Messunsicherheit Unsicherheit Fehlerfortpflanzung Standardfehler Messreihe Konfidenzintervall Student signifikante runden Laborbericht Praktikum partielle Ableitungen, incertezza incertezze propagazione errore standard misure ripetute intervallo di confidenza Student significative arrotondare relazione di laboratorio derivate parziali, uncertainty uncertainties error propagation propagation of uncertainty standard error repeated measurements confidence interval Student significant figures sig figs round lab report practical partial derivatives"
---

# Measurement Uncertainty

Python counts and rounds significant figures with decimal arithmetic, computes the
statistics of repeated measurements (SciPy gives the t quantile), and propagates
uncertainty with partial derivatives computed by SymPy from Peritus's own formula parser.
A second computation checks every result (exact fractions, numerical derivatives). When
you explain a result:

1. Quote `text` (the value as written in a report, e.g. 9.81 ± 0.12) and the other
   numbers exactly as given. Never round again.
2. Walk through the `steps`; for a propagation, name the input with the largest
   `variance_share`, because that is the measurement to improve.
3. Repeat every item of `notes`.
4. Answer in the language of the user's request when it is provided; otherwise in English.

## Filling the form

Pick `operation`:

- `significant_figures`: copy `number` exactly as written, as text, keeping its zeros
  (`"0.004500"`); set `figures` to round, leave it empty to count.
- `repeated`: the measured `values`, `confidence` only if the request gives one
  (default 0.95), `unit`.
- `propagate`: the `expression` of the result (`+ - * / ^`, `sqrt`, `sin`, `ln`, `pi`;
  one letter per quantity, e.g. `4*pi^2*L/T^2`) and, in `variables`, each letter's
  `value` and `uncertainty` (the ± value).
