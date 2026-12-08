---
name: swiss-parental-leave
description: Swiss maternity and paternity allowance (allocation de maternité, congé paternité, Mutterschafts- und Vaterschaftsentschädigung, indennità di maternità e paternità) - daily allowance of 80 % of the income up to CHF 220, for 98 days for the mother and 14 days for the father or the other parent, and the total. Use when someone asks how much they receive during maternity or paternity leave.
license: Apache-2.0
metadata:
  title: How much do I get during maternity or paternity leave?
  version: "0.1.0"
  category: family
  level: workflow
---

# How much do I get during maternity or paternity leave?

Python computes the daily allowance of the income compensation scheme (APG/EO) with exact
fractions; an independent recomputation from the yearly income checks it. When you answer:

1. Lead with the result (`display`): daily allowance, number of days and total; quote the
   amounts exactly as given.
2. Repeat the conditions (nine months insured, five months of work) and that contributions
   are deducted; the employer may pay more.
3. Cite the sources in the data. Point to the compensation office for the claim.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: three to six sentences.
