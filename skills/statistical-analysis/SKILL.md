---
name: statistical-analysis
description: Deterministic statistics on lists of numbers - descriptive statistics, correlation (Pearson or Spearman), simple linear regression (slope and intercept of the least-squares line of y on x) and comparison of two means (Welch t-test), with p-values and fixed caveats. Use when a question asks how numbers are spread, related or different.
license: Apache-2.0
metadata:
  title: Statistical Analysis
  version: "0.1.0"
  category: statistics
  level: workflow
  keywords: "statistique moyenne médiane écart-type corrélation régression comparer groupes, Statistik Mittelwert Median Standardabweichung Korrelation Regression Gruppen vergleichen, statistica media mediana deviazione correlazione regressione confrontare gruppi, pente droite moindres carrés, Steigung Regressionsgerade kleinste Quadrate, pendenza retta minimi quadrati, slope least squares mean median average, Durchschnitt durchschnittlich, valeur moyenne, valore medio, arithmetic mean"
---

# Statistical Analysis

Statistics are computed by SciPy, the headline statistic is recomputed independently
with NumPy, and the interpretation and caveats are fixed rules in the result. When you
explain a result:

1. Quote the statistics exactly as given. Never recompute or round them differently.
2. Repeat the `interpretation` sentences in plain words, then every item of `caveats`.
3. A correlation or a regression never shows a cause. Say so whenever you describe one.
4. A p-value is not the probability that a hypothesis is true. "Not significant" does not
   mean "no effect".
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.

Methods and thresholds are documented in [references/methods.md](references/methods.md).
