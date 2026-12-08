---
name: swiss-profit-allocation
description: Allocation of the profit of a Swiss AG or GmbH (affectation du bénéfice, Gewinnverwendung, impiego dell'utile) - the 5 % allocation to the statutory retained earnings until they reach half of the share capital (CO art. 672, 20 % for a holding), the distributable profit and the 35 % withholding tax on a dividend (impôt anticipé, Verrechnungssteuer, imposta preventiva), grossed up when the company bears it, with the bookings. Use when an accountant asks how much goes to the legal reserve, how much may be distributed or how much withholding tax a dividend costs.
license: Apache-2.0
metadata:
  title: Profit allocation and withholding tax
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "affectation du bénéfice réserve légale réserve légale issue du bénéfice dividende dividendes distribuable impôt anticipé capital-actions capital social report à nouveau perte reportée, Gewinnverwendung gesetzliche Gewinnreserve Gewinnreserve Reserve Dividende ausschütten ausschüttbar Verrechnungssteuer Aktienkapital Stammkapital Gewinnvortrag Verlustvortrag, impiego dell'utile riserva legale riserva da utili dividendo dividendi distribuibile imposta preventiva capitale azionario capitale sociale utile riportato perdita riportata, profit allocation legal reserve statutory retained earnings dividend distributable withholding tax share capital carried forward"
---

# Profit allocation and withholding tax

Python applies CO art. 672 (5 % of the profit, after offsetting a loss carried forward, to
the statutory retained earnings until the statutory reserves reach half of the share
capital, 20 % for a holding), CO art. 675 (dividends only from the balance sheet profit and
free reserves) and the withholding tax of 35 % (LIA art. 13). The GmbH follows the same rules
(CO art. 801). An independent recount checks the reserve and the tax. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Say whether the dividend stays within the distributable amount
   (`dividend_within_limit`) and give the bookings from `entries`.
3. Repeat the assumptions and cite the sources in the data.
4. Do not give tax, legal or accounting advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
