---
name: swiss-payroll
description: Swiss payroll from a gross salary (Lohn, salaire, stipendio) - employee social deductions (AHV/AVS, IV/AI, EO/APG, ALV/AC, BVG/LPP legal minimum), net salary, employer contributions and total employer cost, plus the federal minimum family allowances, with the official parameters of the year. Use for payslip, net salary or cost-of-hire questions in Switzerland.
license: Apache-2.0
metadata:
  title: Swiss Payroll
  version: "0.1.0"
  category: accounting
  level: workflow
  keywords: "salaire brut net déductions AVS cotisations sociales employeur LPP, Lohn Bruttolohn Nettolohn Abzüge AHV Sozialversicherung Arbeitgeber BVG, stipendio salario lordo netto deduzioni AVS contributi datore di lavoro LPP, salary wage gross net deductions"
---

# Swiss Payroll

The parameters of the year (rates, ceilings, BVG coordination amounts, age credits) come
from a pinned table of the official texts. Python computes every line with exact decimals
and an independent recomputation checks net salary and employer cost. When you answer:

1. Lead with the net salary (`display`, per salary payment) and quote the other amounts
   exactly as given: total deductions, employer cost, coordinated BVG salary. Never
   recompute or round differently.
2. List the deduction lines with their rates. Rates are decimals in the data: 0.053 means
   5.3 %.
3. Repeat every assumption: what is not included (accident, sickness, cantonal family
   contributions unless given, fees, withholding tax) matters as much as the figures.
   The BVG amount is the legal minimum; the employee's pension fund usually differs.
4. Cite the year of the parameters and their legal sources (law and SR number).
5. Do not give legal or tax advice.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: four to eight sentences.
