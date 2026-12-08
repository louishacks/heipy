---
name: swiss-depreciation
description: Depreciation schedule of a business asset (amortissements, Abschreibungen, ammortamenti) with the ESTV normal rates of notice A 1995 - vehicles, machines, IT, furniture, buildings - declining on the book value or straight-line at half the rate, or straight-line over a useful life; the first year pro rata from the acquisition date. Use when someone asks how much of an asset they can write off each year.
license: Apache-2.0
metadata:
  title: How much can I depreciate?
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "amortir amortissement ordinateurs véhicule machine durée d'utilisation prorata temporis acquis mis en service, abschreiben Abschreibung Computer Fahrzeug Maschine Nutzungsdauer pro rata angeschafft, ammortizzare ammortamento computer veicolo macchina durata d'utilizzo pro rata acquistato, depreciate depreciation computers vehicle machine write off useful life pro rata acquired"
---

# How much can I depreciate?

Python applies the ESTV normal rate (or 1/useful life) year by year with exact fractions, the first year pro rata temporis (30/360) when an acquisition date is given; a closed formula checks the book value. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption and cite the sources in the data.
3. Say that the ESTV rates are the normal rates for the direct federal tax and that higher depreciation must be justified.
4. Do not give tax, legal or financial advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
