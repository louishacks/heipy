---
name: swiss-commune-lookup
description: Find a Swiss canton, commune, locality or postal code (NPA, PLZ, NAP) in the official registers (BFS commune register, swisstopo directory of localities) and give its canton, commune, BFS number, district and postal codes. Also gives today's commune of a former, merged commune. Use when the user asks in which canton or commune a place or postal code is, or for a commune's BFS number or postal codes.
license: Apache-2.0
metadata:
  title: Swiss Communes and Postal Codes
  version: "0.1.0"
  category: swiss-data
  level: workflow
  keywords: "commune NPA code postal localité canton numéro OFS fusion district, Gemeinde PLZ Postleitzahl Ortschaft Kanton BFS-Nummer Fusion Bezirk, comune NAP numero postale località cantone numero UST fusione distretto, commune municipality postal code zip locality canton BFS number merger district"
---

# Swiss Communes and Postal Codes

The places come from a local copy of the official registers (BFS commune register with
its mutations since 1960; swisstopo directory of localities with postal codes). Nothing is
guessed by the model. When you answer:

1. Give the commune, its canton and its BFS number for each place in `places`, in the
   order given. For a postal code, give the locality and the commune(s) it covers.
2. If `exact` is false, say that the name was not found as written and give the closest
   names found; ask the user to confirm.
3. If several places match, list them and say which details would tell them apart.
4. For a `former_commune`, say that it merged or was renamed on `former_until` and name
   today's commune.
5. Give the state date of the registers (in `assumptions`) and the sources.
6. Answer in the language of the user's request when it is provided; otherwise in English.
