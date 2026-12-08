---
name: swiss-late-interest
description: Late interest on an unpaid invoice (intérêt moratoire, Verzugszins, interessi di mora) - 5 % a year under art. 104 CO, or a higher agreed rate, from the day of default to the payment, actual/365 or 30/360. Use when someone asks how much default interest an unpaid amount bears.
license: Apache-2.0
metadata:
  title: How much late interest can I claim?
  version: "0.1.0"
  category: business
  level: workflow
---

# How much late interest can I claim?

Python counts the days and computes the interest with exact fractions; an independent recount on the calendar checks it. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption and cite the sources in the data.
3. Say from when the debtor is in default: the day after an agreed due date, otherwise after a reminder (art. 102 CO).
4. Mention that the payment reminder letter can carry this amount.
5. Do not give tax, legal or financial advice.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: three to six sentences.
