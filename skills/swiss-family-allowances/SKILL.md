---
name: swiss-family-allowances
description: Swiss family allowances by canton (allocations familiales, Familienzulagen, assegni familiari) - child allowance and training allowance per child and month, higher amounts by age or from the third child, and the birth allowance where the canton pays one, from the OFAS table. Use when someone asks how much family or child allowance they receive in a canton.
license: Apache-2.0
metadata:
  title: How much family allowance do I get?
  version: "0.1.0"
  category: family
  level: workflow
---

# How much family allowance do I get?

Python reads the canton's row of the pinned OFAS table (2026 amounts; the 2027 table is
added when the OFAS publishes it) and applies the age, training and rank rules; an
independent recomputation checks every child and the federal minimum. When you answer:

1. Lead with the result (`display`) and give the amount of each child exactly as given;
   never recompute or round differently.
2. Say that the canton of the employer applies to employees, that only one parent receives
   the allowance for a child, and repeat the other assumptions.
3. Name the source (OFAS table) and the year. Point to the family allowance fund of the
   employer for the claim.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: three to six sentences.
