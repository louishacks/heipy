# Methodology

All rates are decimals (0.05 = 5 %) and nominal annual rates. With `n` compounding (or
payment) periods per year, the rate per period is `i = r / n` and the number of periods
is `N = n * t`. Currency amounts are rounded to 2 decimals; ratios to 10 decimals. Each result also has
a deterministic `display` string (`CHF 26'532.98`, `0.91 %`) for people and for the
explanation step. `future_value` starts from `present_value = 0` unless given.

| Operation | Formula | Notes |
|---|---|---|
| `compound_interest` | `A = P (1 + r/n)^(n t)` | yearly balances in `schedule` |
| `future_value` | `FV = PV (1+i)^N + PMT ((1+i)^N - 1) / i`, times `(1+i)` if payments at period start | `PMT` paid each period; `i = 0` gives `PV + PMT N` |
| `present_value` | `PV = (FV - PMT ((1+i)^N - 1) / i [(1+i)]) / (1+i)^N` | negative when payments alone exceed `FV` |
| `inflation_adjustment` | factor `F = prod(1 + pi_k)` (or `(1 + pi)^t`); purchasing power `A / F`, future cost `A F` | rates are inputs, not retrieved data |
| `growth_rate` | `CAGR = (end / start)^(1/t) - 1`; without `t`: `end / start - 1` | `start > 0` |
| `payment` | savings goal: `PMT = (FV - PV(1+i)^N) i / ((1+i)^N - 1)` (0 when `PV` already reaches the goal); loan: `PMT = PV i (1+i)^N / ((1+i)^N - 1)`; divided by `1+i` for payments at period start | `payments_per_year` defaults to 12 |

## Verification

`finance.calculate` uses numpy-financial. `finance.verify` recomputes the same quantity in
plain Python (closed forms, logarithms for inflation) and the workflow fails if the two
differ by more than one cent (amounts) or 1e-8 (ratios).

## Limits

No taxes, fees, withdrawals, variable rates or day-count conventions. Not investment
advice.
