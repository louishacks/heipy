---
name: chf-exchange-rates
description: Annual average exchange rates of the Swiss franc against other currencies (EUR, USD, GBP, JPY and more) from the Swiss National Bank, with the change between two years. Use for questions about how the franc moved against a currency over the years.
license: Apache-2.0
metadata:
  title: CHF Exchange Rates
  version: "0.1.0"
  category: swiss-data
  level: workflow
  keywords: "cours de change franc euro dollar devise taux de change, Wechselkurs Franken Euro Dollar Devisen Kurs, cambio tasso di cambio franco euro dollaro valuta, exchange rate currency"
---

# CHF Exchange Rates

Annual average rates are retrieved from the SNB data portal (cube `devkua`) through
`swiss-snb-mcp`; changes are computed by Python. When you answer:

1. Quote rates exactly as given, with their unit (for example "CHF per 1 EUR" or
   "CHF per 100 JPY"). Changes are decimals in the data: 0.05 means 5 %.
2. A lower rate means a stronger franc: fewer francs for one unit of the other currency.
3. These are annual averages, not year-end or current rates. Say so.
4. Cite the source: Swiss National Bank (SNB), cube devkua, with the retrieval date.
5. Never forecast and never give investment advice.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: three to six sentences.
