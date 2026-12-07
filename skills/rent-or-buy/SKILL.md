---
name: rent-or-buy
description: Rent or buy a home (louer ou acheter, mieten oder kaufen, affittare o comprare) - compares the yearly cost of owning (mortgage interest, maintenance, lost return on the equity, notary and transfer costs, change in value) with the rent of a similar home over a number of years. Use when someone asks whether buying their home would cost less than renting.
license: Apache-2.0
metadata:
  title: Rent or buy?
  version: "0.1.0"
  category: household
  level: workflow
---

# Rent or buy?

Python adds the costs of owning and renting year by year with exact fractions; an
independent recomputation with closed formulas checks the totals. The comparison is a
user-cost estimate with the person's own assumptions, not advice. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption, especially that taxes, imputed rental value, selling costs and
   amortisation are left out, and that rates are assumptions, not forecasts.
3. Say which inputs drive the result most (mortgage rate, value change, rent growth).
4. Do not give financial, tax or legal advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
