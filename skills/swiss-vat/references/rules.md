# Swiss VAT rules used by `swiss-vat`

Pinned in `src/peritus/tools/vat.py`, checked on 2026-12-07 against the texts in force on
Fedlex. Re-check every January and whenever a change is voted.

| Period | Standard | Reduced | Accommodation | Source |
|---|---|---|---|---|
| 2018-01-01 to 2023-12-31 | 7.7 % | 2.5 % | 3.7 % | LTVA art. 25 (earlier version) |
| from 2024-01-01 | 8.1 % | 2.6 % | 3.8 % (until 2027-12-31 at most, art. 25 al. 4) | LTVA art. 25 |

The rise of the standard rate to 8.5 % for the 13th AHV pension was rejected in the vote
of 2026-11-29.

Net tax rates (SR 641.202.62, from 2025-01-01): 0.1, 0.6, 1.3, 2.1, 3.0, 3.7, 4.5, 5.3,
6.2 and 6.8 %. The method is open to taxpayers with taxable turnover up to CHF 5,024,000
and tax up to CHF 108,000 a year (art. 37 al. 1 LTVA). Registration: worldwide turnover
from taxable supplies of CHF 100,000 or more; CHF 250,000 for volunteer-run non-profit
sports and cultural associations and public-interest organisations (art. 10 al. 2).

| Operation | Headline (`result`) | Formula |
|---|---|---|
| `add_vat` | amount including VAT | `net x (1 + rate)` |
| `extract_vat` | VAT in the amount | `gross x rate / (1 + rate)` |
| `effective_method` | VAT due (negative = refund) | output tax of each sale - input tax |
| `net_tax_rate_method` | VAT due | `turnover incl. VAT x net tax rate` |
| `compare_methods` | net-tax-rate due - effective due | both as above |
| `registration_check` | 1 = must register, 0 = exempt | `turnover >= threshold` |

Amounts are exact decimals, rounded to the centime (half up) only in the output.
`vat.verify` recomputes the headline with Python fractions; the run fails if the two differ
by more than half a centime.

Not covered: the choice of net tax rate for a sector (the user gives the rate approved by
the ESTV), the flat-rate method for public bodies, imports, reverse charge, margin taxation.
