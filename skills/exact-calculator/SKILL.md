---
name: exact-calculator
description: Exact arithmetic on numbers the user gives - sums, differences, products, ratios, percentages of an amount, powers, roots and rounding. Use for plain calculations that no more specific skill (finance, VAT, payroll, statistics such as means, correlation or regression) covers.
license: Apache-2.0
metadata:
  title: Exact Calculator
  version: "0.1.0"
  category: math
  level: workflow
  keywords: "calcul calculer combien font pourcentage de, rechnen berechnen ergibt Prozent von, calcola calcolo quanto fa percentuale di, calculate compute percent of, total somme additionner partager parts égales chacun par personne, Summe Total addieren aufteilen teilen gleiche Teile pro Person, somma totale sommare dividere parti uguali ciascuno a testa, sum total add up split share equal parts each per person"
---

# Exact Calculator

The expression is evaluated by Python with exact fractions, then evaluated again with
50-digit decimals; only then is it explained. When you explain a result:

1. Never recompute, round differently or "correct" the figure. Quote `decimal` exactly.
2. Restate the expression in words, with the numbers the user gave.
3. If `exact` is false, say that a root or a non-integer power was approximated to more
   than 15 significant digits.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: one to three sentences.

## Writing the expression

Write the calculation the request asks for, using only the numbers it states:
`+ - * / ^`, parentheses, `x%` (x / 100), `round(x, digits)` (half up), `abs`, `min`,
`max`, `sqrt`. Thousands may be written `10'000`; decimals use a point. Do not compute
any part yourself: put every step in the expression.
