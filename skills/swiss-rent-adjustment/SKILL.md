---
name: swiss-rent-adjustment
description: Swiss rent adjustment (baisse de loyer, Mietzinssenkung, riduzione della pigione) from the reference mortgage rate (taux de référence, Referenzzinssatz) - how much a net rent may fall or rise since it was fixed, optionally with 40 % of inflation and general cost increases, and a ready-to-send reduction request letter. Use when a tenant asks whether their rent can go down, or a landlord checks an increase.
license: Apache-2.0
metadata:
  title: Can my rent go down?
  version: "0.1.0"
  category: housing
  level: workflow
---

# Swiss rent adjustment

The reference rate history is a pinned table of the Federal Office for Housing (every change
since 2008). Python counts the quarter points, applies OBLF art. 13 (+3 % per +0.25 point,
-2.91 % per -0.25 point, 5.66 % for two points down...) and art. 16 (40 % of the CPI rise),
an independent recomputation checks the result, and a fixed letter template is filled with
the figures. When you answer:

1. Lead with the new net rent (`display`) and the monthly change (`change_amount`, negative
   for a reduction), quoted exactly. Name the basis rate and the current rate with its date.
2. If a letter was drafted, say so and list the blanks to fill in; do not rewrite it.
3. Repeat the assumptions: inflation and cost increases the landlord may offset, net rent
   only, the deadlines (30 days to answer, then 30 days to go to the conciliation authority).
4. Cite the sources: BWO/OFL reference rate table, OBLF art. 13 and 16, CO art. 270a.
5. Do not give legal advice; point to a tenants' association or the conciliation authority
   for a specific case.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: four to eight sentences.
