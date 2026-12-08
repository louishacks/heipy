---
name: equation-solver
description: Solves equations and systems of equations exactly - linear and quadratic equations, polynomials, fractions with the unknown in a denominator, exponentials, logarithms, trigonometric equations and systems of up to four equations - with steps (discriminant, factoring, excluded values). Use for school or apprenticeship algebra; not for plain arithmetic.
license: Apache-2.0
metadata:
  title: Equation Solver
  version: "0.1.0"
  category: math
  level: workflow
  keywords: "équation résoudre inconnue système d'équations second degré discriminant racines solution trouver x, Gleichung lösen Unbekannte Gleichungssystem quadratische Diskriminante Nullstellen Lösung, equazione risolvere incognita sistema di equazioni secondo grado discriminante radici soluzione, equation solve unknown system quadratic discriminant roots solution find x"
---

# Equation Solver

The equations are read by Peritus's own parser (never evaluated as code), solved exactly
by SymPy in a time-limited worker, and each solution is substituted back into every
equation with 40-digit arithmetic. When you explain a result:

1. Quote the solutions exactly as given (`exact`, and `decimal` for decimals). Never
   solve again or round differently.
2. Walk through `steps` in plain words: what was moved, the discriminant, the factoring.
3. If `solution_sets` is 0, say there is no real solution; name `complex_solutions` if
   any. If `excluded` is not empty, say which values are forbidden and why.
4. If `infinite` is true, give `general_solution` and say that there are infinitely many.
5. Answer in the language of the user's request when it is provided; otherwise in English.

## Writing the equations

Copy each equation from the request into `equations`, one string per equation:
`+ - * / ^`, parentheses, products written `2x` or `2*x`, `sqrt(x)`, `root(x, 3)`,
`sin`, `cos`, `tan` (radians), `exp`, `ln(x)` (natural), `log(x, 10)`, `abs`, `pi`, `e`.
Letters are one character (`x`, `y`) with an optional index (`x1`, `v_0`). Do not solve
or simplify anything yourself. If letters other than the unknowns appear, list the
unknowns in `unknowns`.
