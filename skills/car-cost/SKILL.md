---
name: car-cost
description: Monthly cost of owning a car (coût d'une voiture, Autokosten, costo di un'auto) - depreciation from purchase and resale value, fuel or electricity from consumption and price, insurance, tax, maintenance and other costs, optional interest on the capital, per month and per km. Use when someone asks what their car really costs.
license: Apache-2.0
metadata:
  title: What does my car really cost a month?
  version: "0.1.0"
  category: household
  level: workflow
  keywords: "voiture coût auto kilomètres essence électrique assurance, Auto Fahrzeug Kosten Kilometer Benzin Elektroauto Versicherung, auto macchina costo chilometri benzina elettrica assicurazione, car vehicle cost"
---

# What does my car really cost a month?

Python adds depreciation, energy and the fixed costs the person gives, with exact fractions. An independent recomputation checks the figures. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption: they say what is a rule, what is practice and what the person
   gave.
3. Cite the sources in the data. Do not give financial, tax or legal advice.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: three to six sentences.
