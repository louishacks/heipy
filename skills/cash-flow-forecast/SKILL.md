---
name: cash-flow-forecast
description: 12-month cash-flow forecast of a small business (plan de trésorerie, Liquiditätsplan, piano di liquidità) - opening balance plus monthly, quarterly or yearly receipts and payments (sales, salaries, rent, VAT, social charges), with the lowest balance and the months in the red. Use when someone asks whether their cash will last.
license: Apache-2.0
metadata:
  title: Will I have enough cash in the next 12 months?
  version: "0.1.0"
  category: business
  level: workflow
---

# Will I have enough cash in the next 12 months?

Python adds every receipt and payment month by month with exact fractions; an independent count of the payments of each item checks the totals. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption and cite the sources in the data.
3. Name the lowest balance and the months in the red first if there are any.
4. Do not give tax, legal or financial advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
