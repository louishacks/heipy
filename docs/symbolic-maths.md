# Symbolic maths and physics formulas

Three skills for pupils, apprentices and students: `equation-solver`, `calculus` and
`physics-formulas`. They use [SymPy](https://www.sympy.org) (BSD licence) for exact
algebra and mpmath (BSD, a SymPy dependency) for the numerical second check.

## How the model hands an expression to Python

The model never computes. It copies the expression from the request as text
(`"2x^2 - 3x - 5 = 0"`) and, for `calculus` and `physics-formulas`, picks an operation or a
formula from a fixed list. Python does the rest:

1. **Parse.** `peritus.tools.symbolic.parse` is a recursive-descent parser written in
   Peritus. It accepts numbers, `+ - * / ^`, parentheses, implicit products (`2x`,
   `3(x+1)`), `²` `³` `√` `π`, an allowlist of functions (sin, cos, tan, their inverses and
   hyperbolic forms, exp, ln, `log(x, base)`, log10, log2, sqrt, `root(x, n)`, abs) and
   one-letter variables with an optional index (`x`, `x1`, `v_0`) or Greek letter names.
   Anything else is refused with a message the model can act on. `log(x)` alone is refused
   because schools disagree on its base.
2. **Build.** The parse tree is turned into SymPy objects node by node. SymPy's own
   readers (`sympify`, `parse_expr`) call Python's `eval`, so they are never given text; a
   test checks that the module does not call them (nor `lambdify`, `eval` or `exec`).
3. **Compute in a worker.** `solve`, `integrate` and `limit` can run for a very long time.
   All SymPy work runs in one long-lived worker process (started with `spawn`), which is
   killed and restarted when a request takes more than 8 seconds. On Linux and macOS the
   worker's address space is capped at 1 GB. Requests are served one at a time.
4. **Limits.** At most 300 characters, 200 tokens, nesting depth 30, numbers of 30 digits,
   numeric exponents up to 100 and 4 equations or unknowns.
5. **Check a second way.** Every result is checked independently, without SymPy where
   possible, by evaluating the parse tree with mpmath:
   - equations: each solution is substituted into each original equation (40 digits);
     for one polynomial or rational equation, the real roots of the numerator are counted
     again with `nroots` (other poles excluded); periodic solutions are substituted for
     n = -1, 0, 1, 2;
   - derivatives: numerical differentiation at three sample points;
   - indefinite integrals: the derivative of the result is compared with the integrand;
   - definite integrals: numerical quadrature;
   - limits: Richardson extrapolation from each side asked; for an infinite limit, the
     function must exceed 10^6 in absolute value next to the point.
6. **Explain.** The model explains the steps (`steps`) and quotes the results through
   placeholders; it is told not to solve again.

## Physics formulas

`physics-formulas` uses a fixed table of 15 formulas, each a product of powers
(`h = g*t^2/2`, `U = R*I`, `E = m*v^2/2`, ...), so any letter can be the unknown. Units
are converted to SI with exact fractions (`km/h` = 5/18 m/s, `kWh` = 3.6 MJ, `°C` for a
temperature difference). SymPy solves the formula for the unknown; `physics.verify` puts
the result back into the original formula with fractions only. When `g` is not given, it
is 9.81 m/s² (standard gravity 9.80665 m/s², rounded as in school formula books) and the
result says so in `assumed`. Units are case-sensitive (`mW` is not `MW`).

## Not covered yet

Inequalities, matrices, geometry, statistics of distributions, units beyond the table,
and step-by-step derivations rule by rule (SymPy does not expose them; the steps show the
term-by-term split, the discriminant, factoring, the antiderivative and F(b) - F(a)).
