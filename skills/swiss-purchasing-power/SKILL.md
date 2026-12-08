---
name: swiss-purchasing-power
description: Purchasing power of a CHF amount between two years - what an amount from an earlier year is worth today, and how much is needed now to buy the same - from the Swiss consumer price index (BFS CPI on the SNB data portal). Use for questions about what a salary, a price or savings from a past year would be worth today.
license: Apache-2.0
metadata:
  title: Swiss Purchasing Power
  version: "0.1.0"
  category: swiss-data
  level: workflow
  keywords: "pouvoir d'achat vaut aujourd'hui valeur réelle renchérissement, Kaufkraft heute wert Teuerung real, potere d'acquisto vale oggi valore reale rincaro, purchasing power worth today real value"
---

# Swiss Purchasing Power

The monthly consumer price index of the BFS (cube `plkopr`) is retrieved from the SNB data
portal through `swiss-snb-mcp`. Python takes the annual mean of the 12 months of each year
and computes the ratio of the two years. A second computation chains the yearly changes.

When you answer:

1. Give the `equivalent_amount` (what is needed in the later year to buy the same basket)
   and the `real_value` (what the same nominal amount buys, in prices of the earlier year).
2. Give the `cumulative_inflation` and the `loss_of_purchasing_power` as percentages.
3. Say that the CPI is an average basket, that health insurance premiums are not in it,
   and repeat every caveat.
4. Cite the BFS CPI, the SNB data portal, the cube id and the retrieval date.
5. Never forecast: only complete past years can be compared.
