---
name: swiss-lamal-deductible
description: Swiss health insurance deductible choice (franchise LAMal, Franchise KVG, franchigia LAMal) - yearly cost of each deductible from the premiums the person gives and the medical costs expected (premiums, deductible, 10 % co-payment up to 700), the cheapest option and the costs from which a low deductible pays off. Use when someone compares LAMal deductibles; premiums per insurer come from priminfo.admin.ch.
license: Apache-2.0
metadata:
  title: Which LAMal deductible should I choose?
  version: "0.1.0"
  category: health
  level: workflow
  keywords: "franchise assurance maladie LAMal prime caisse maladie, Franchise Krankenkasse Prämie Grundversicherung KVG, franchigia cassa malati premio assicurazione malattia LAMal, health insurance deductible premium"
---

# Which LAMal deductible should I choose?

Python applies OAMal art. 93 and 103 to the premiums the person gives (premiums per insurer are on priminfo.admin.ch), with exact fractions. An independent recomputation checks the figures. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption: they say what is a rule, what is practice and what the person
   gave.
3. Cite the sources in the data. Do not give financial, tax or legal advice.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: three to six sentences.
