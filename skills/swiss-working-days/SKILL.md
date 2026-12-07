---
name: swiss-working-days
description: Swiss working days (jours ouvrables, Arbeitstage, giorni lavorativi) by canton - count the working days between two dates, or find the date a number of working days after or before a date, skipping weekends and the canton's public holidays (jours fériés, Feiertage). Use for delivery dates, deadlines in working days or monthly working-day counts.
license: Apache-2.0
metadata:
  title: How many working days until...?
  version: "0.1.0"
  category: dates
  level: workflow
---

# Swiss working days

Public holidays of the 26 cantons come from the `holidays` package (cantonal law). Python
counts or adds working days (Monday to Friday minus public holidays and any extra days off
given) and an independent recount checks the figure. When you answer:

1. Lead with the result (`display`): the number of working days or the date.
2. Name the public holidays that fell on weekdays in the period, and say which fell on a
   weekend when that explains the count.
3. Repeat the assumptions: customary and company holidays are not included unless given;
   some holidays apply only to part of a canton.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: two to five sentences.
