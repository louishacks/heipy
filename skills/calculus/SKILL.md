---
name: calculus
description: Derivatives (up to the 5th order), integrals (indefinite, definite or improper) and limits of a function of one variable, computed exactly with SymPy and checked numerically, with steps. Use for analysis exercises at school, in an apprenticeship or at university.
license: Apache-2.0
metadata:
  title: Derivatives, Integrals and Limits
  version: "0.1.0"
  category: math
  level: workflow
  keywords: "dérivée dériver primitive intégrale intégrer limite fonction tend vers, Ableitung ableiten Stammfunktion Integral integrieren Grenzwert Funktion strebt gegen, derivata derivare primitiva integrale integrare limite funzione tende a, derivative differentiate antiderivative integral integrate limit function tends to"
---

# Derivatives, Integrals and Limits

The function is read by Peritus's own parser (never evaluated as code) and SymPy
computes the result in a time-limited worker. mpmath then checks it numerically:
derivatives against numerical differentiation, integrals against quadrature, limits
against extrapolation. When you explain a result:

1. Quote `result` (exact) and `decimal` (decimal, when there is one) exactly as given.
2. Walk through `steps` in plain words (term by term, antiderivative, F(b) - F(a)).
3. For an indefinite integral, add the constant: F(x) + C.
4. Answer in the language of the user's request when it is provided; otherwise in English.

## Writing the request

Pick `operation`: `derivative` (with `order`), `integral` (with `lower` and `upper` for a
definite integral; `oo` is infinity) or `limit` (with `point` and, for a one-sided
limit, `direction` `left` or `right`). Copy the function into `expression`: `+ - * / ^`,
products `2x`, `sqrt`, `sin`, `cos`, `tan` (radians), `exp`, `e^x`, `ln(x)`,
`log(x, 10)`, `abs`, `pi`. Do not differentiate or integrate anything yourself.
