---
name: differential-equations
description: Ordinary differential equations of order 1 to 3 (separable, linear, constant coefficients, Bernoulli) solved exactly with SymPy, with initial conditions, the characteristic equation and the value of the solution at a point; each solution is put back into the equation numerically. Use for analysis, physics and biology exercises (decay, cooling, oscillators, logistic growth).
license: Apache-2.0
metadata:
  title: Differential Equations
  version: "0.1.0"
  category: math
  level: workflow
  keywords: "équation différentielle EDO conditions initiales solution générale équation caractéristique oscillateur décroissance exponentielle croissance logistique refroidissement, Differentialgleichung DGL Anfangsbedingungen allgemeine Lösung charakteristische Gleichung Schwingung exponentieller Zerfall logistisches Wachstum Abkühlung, equazione differenziale EDO condizioni iniziali soluzione generale equazione caratteristica oscillatore decadimento esponenziale crescita logistica raffreddamento, differential equation ODE initial conditions general solution characteristic equation oscillator exponential decay logistic growth cooling"
---

# Differential Equations

The equation is read by Peritus's own parser (never evaluated as code) and SymPy's
`dsolve` solves it in a time-limited worker. mpmath then checks every solution without
SymPy: it differentiates the solution numerically and puts it back into the equation at
several points, and checks the initial conditions. When you explain a result:

1. Quote `solutions` (and `y_at`, when there is one) exactly as given.
2. Name the `method` in plain words and walk through `steps` (characteristic equation and
   its roots, general solution, constants fixed by the initial conditions).
3. When `constants` is not empty, say that C1, C2 are arbitrary constants.
4. Answer in the language of the user's request when it is provided; otherwise in English.

## Writing the request

Copy the equation into `equation` with derivatives written `y'`, `y''`, `y'''` or
`dy/dx`, and products `3y'`, `0.5y`. Every parameter must be a number: if the request
names a parameter without a value (k, ω), ask for it. Set `function` and `variable` when
they are not y and x (`N` and `t` for dN/dt = 0.3N). Copy each initial condition as
written, e.g. `y(0) = 1`, `y'(0) = 0`. Put the point where the solution is wanted in
`at`. Do not solve anything yourself.
