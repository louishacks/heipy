---
name: swiss-mortgage-affordability
description: Swiss mortgage affordability (capacité hypothécaire, Tragbarkeit, sostenibilità ipotecaria) - yearly costs of a home purchase with the imputed interest rate, amortisation to two thirds and running costs, their share of gross income, the equity check and the highest price the equity and the income allow. Use when someone asks whether they can afford a flat or a house in Switzerland.
license: Apache-2.0
metadata:
  title: Can I afford this home?
  version: "0.1.0"
  category: housing
  level: workflow
  keywords: "hypothèque achat maison appartement propriété fonds propres revenu capacité financière, Hypothek Eigenheim Haus Wohnung kaufen Eigenkapital Tragbarkeit Einkommen, ipoteca casa appartamento acquisto fondi propri sostenibilità reddito, mortgage home buy equity"
---

# Can I afford this home?

Python applies the minimum requirements of the Swiss Bankers Association and the usual bank practice (5 % imputed rate, 1 % running costs, one third of income, 20 % equity), all of which the person can change, with exact fractions. An independent recomputation checks the figures. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption: they say what is a rule, what is practice and what the person
   gave.
3. Cite the sources in the data. Do not give financial, tax or legal advice.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: three to six sentences.
