---
name: swiss-economic-indicators
description: Swiss annual inflation (consumer price index, CPI) by year, computed from the official monthly CPI published on the SNB data portal. Use for questions about Swiss inflation, price changes or the cost of living over the years.
license: Apache-2.0
metadata:
  title: Swiss Economic Indicators
  version: "0.1.0"
  category: swiss-data
  level: workflow
---

# Swiss Economic Indicators

Version 0.1 covers inflation. The monthly consumer price index (BFS, published in SNB
cube `plkopr`) is retrieved through `swiss-snb-mcp`; annual averages and their changes are
computed by Python. When you answer:

1. Quote figures exactly as given. Changes are decimals in the data: 0.021 means 2.1 %.
2. Say that annual inflation is the change of the annual average CPI, and which years it
   covers.
3. Cite the source: the CPI of the Swiss Federal Statistical Office as published on the
   SNB data portal (cube plkopr), with the retrieval date.
4. Official annual inflation figures are rounded to one decimal; say so if your figure
   has more decimals. Repeat every caveat.
5. Never forecast and never explain causes: the data does not say why prices changed.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: three to six sentences.
