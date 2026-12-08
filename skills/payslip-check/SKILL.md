---
name: payslip-check
description: Check a monthly payslip read from a PDF - employee AHV/IV/EO (AVS/AI/APG) and ALV (AC) contributions at the rates of its year, and gross minus deductions plus allowances = net. Use when someone uploads a payslip (fiche de salaire, Lohnabrechnung, busta paga) as a PDF and asks whether it is correct.
license: Apache-2.0
metadata:
  title: Is this payslip correct?
  version: "0.1.0"
  category: accounting
  level: workflow
  keywords: "fiche de salaire bulletin de salaire décompte PDF vérifier AVS AC LPP net brut, Lohnabrechnung Lohnzettel PDF prüfen AHV ALV BVG netto brutto, busta paga cedolino PDF verificare AVS AD LPP netto lordo, payslip PDF check"
---

# Is this payslip correct?

The amounts come from the payslip (each with the page where it was found) and the person
confirms them; Python only recomputes. When you explain the result:

1. Lead with the verdict: `all_ok`, or the number of `issues`.
2. Quote each check's message as given. Never recompute or round differently.
3. Say that BVG/LPP, accident (NBU/AANP), daily sickness and withholding tax depend on the
   employer's plans and the canton, so they are listed but not checked.
4. A difference of up to 5 centimes is accepted (rounding to 0.05).
5. Cite the sources in the data.
