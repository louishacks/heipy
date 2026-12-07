---
name: leasing-or-loan
description: Leasing or loan for a car or equipment (leasing ou crédit, Leasing oder Kredit, leasing o prestito) - effective yearly rate hidden in a leasing offer from the price, down payment, instalments and residual value, and the cost of leasing against a loan at a given rate. Use when someone asks whether a leasing is expensive or a loan would cost less.
license: Apache-2.0
metadata:
  title: Leasing or loan?
  version: "0.1.0"
  category: business
  level: workflow
---

# Leasing or loan?

Python solves the effective leasing rate and compares both costs; an independent recomputation discounts the instalments at that rate and recomputes the loan instalment. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption and cite the sources in the data.
3. Say that the asset is returned at the end of the leasing and kept with the loan.
4. Do not give tax, legal or financial advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
