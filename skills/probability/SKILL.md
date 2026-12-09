---
name: probability
description: Probabilities and counting - binomial and Poisson probabilities (exactly, at most, at least, between), normal distribution probabilities and quantiles with z-scores, factorials, combinations and permutations (with or without repetition). Use for probability exercises at school or university and for quick risk estimates in research.
license: Apache-2.0
metadata:
  title: Probability and Combinatorics
  version: "0.1.0"
  category: math
  level: workflow
  keywords: "probabilité loi binomiale loi de Poisson loi normale gaussienne quantile z combinaisons permutations arrangements factorielle dénombrement au moins au plus exactement tirage dés pile ou face loto moyenne écart-type, Wahrscheinlichkeit Binomialverteilung Poisson-Verteilung Normalverteilung Quantil Kombinationen Permutationen Fakultät Kombinatorik mindestens höchstens genau Ziehung Würfel Münzwurf Lotto Mittelwert Standardabweichung, probabilità distribuzione binomiale distribuzione di Poisson distribuzione normale quantile combinazioni permutazioni fattoriale calcolo combinatorio almeno al massimo esattamente estrazione dadi testa o croce lotto media deviazione standard, probability binomial Poisson normal distribution quantile z-score combinations permutations factorial counting at least at most exactly draw dice coin lottery mean standard deviation"
---

# Probability and Combinatorics

SciPy computes the probabilities and quantiles and Python's integers the counts; a second
computation checks every result (binomial sums in exact fractions, Poisson and normal
with 40-digit mpmath, counts as products of integers). When you explain a result:

1. Quote `probability` (and `percent`), `quantile`, `z` or `exact` exactly as given.
2. Say which event was computed (`event`) and with which parameters, then the `steps`.
3. Repeat every item of `notes`.
4. Answer in the language of the user's request when it is provided; otherwise in English.

## Filling the form

Pick `operation`:

- `binomial`: `n` trials, success probability `p` (0 to 1: write 0.3 for 30 %), `event`
  and `k` (`k2` too for `between`). "At least 3" is `at_least`, "more than 3" is
  `more_than`, "fewer than 3" is `less_than`, "at most 3" is `at_most`.
- `poisson`: mean `rate` (λ) for the interval of the question, `event`, `k`, `k2`.
  If the rate is given for another interval, do not convert it: ask.
- `normal`: `mean`, `sd`, `event` (`below`, `above`, `between` with `x` and `x2`, or
  `quantile` with `probability`).
- `combinatorics`: `kind` (`factorial`, `combinations` when order does not matter,
  `permutations` when it does, `combinations_with_repetition`,
  `arrangements_with_repetition` = n^k), `n`, `k`.
