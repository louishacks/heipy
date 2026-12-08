---
name: swiss-payroll-batch
description: Monthly payslips for several employees at once (fiches de salaire, Lohnabrechnungen, buste paga), for example from a CSV export with one row per employee - AHV/IV/EO, ALV, BVG minimum and accident deductions, net salary and employer cost per employee, with company totals. Use when a small company wants the payroll of its whole team.
license: Apache-2.0
metadata:
  title: Payslips for my whole team
  keywords: "fiches de salaire salaires employés équipe Lohnabrechnungen Lohnabrechnung Monatslohn Löhne Mitarbeitende Team buste paga stipendi dipendenti"
  version: "0.1.0"
  category: business
  level: workflow
---

# Payslips for my whole team

Python runs the payroll of `swiss-payroll` for every employee with the pinned parameters of
the year; an independent recomputation with exact fractions checks every payslip and the
totals. A CSV with the columns `name`, `gross_salary`, `age`, `salaries_per_year`,
`children_under_16` and `children_in_training` fills the table directly. When you answer:

1. Lead with the result (`display`) and the totals; quote amounts exactly as given.
2. Repeat the assumptions: federal minimums only (BVG minimum plan, accident and family
   allowance rates as given), no withholding tax, no cantonal extras.
3. Do not name or compare individual salaries unless asked.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: three to six sentences.
