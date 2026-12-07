---
name: swiss-vacation-days
description: Swiss holiday entitlement (jours de vacances, Ferientage, giorni di vacanza) - legal minimum of 4 weeks (5 up to age 20), part-time and contract days, pro rata for a year started or ended during the year, reduction for long absences (CO 329b) and days left after the days already taken. Use when someone asks how many holiday days they have or have left.
license: Apache-2.0
metadata:
  title: How many holiday days are left?
  version: "0.1.0"
  category: work
  level: workflow
---

# Swiss holiday entitlement

Python applies CO art. 329a (minimum, pro rata) and 329b (reductions for absence) with
exact fractions; an independent recomputation checks the result. When you answer:

1. Lead with the result (`display`): the days left, or the entitlement when no days taken
   are given; then the entitlement and any reduction, quoted exactly.
2. Repeat the assumptions (calendar year, pro rata, how absences reduce holidays).
3. Cite CO art. 329a and 329b. Do not give legal advice.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: two to five sentences.
