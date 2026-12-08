---
name: swiss-payroll-reconciliation
description: Yearly payroll reconciliation of a Swiss company (concordance des salaires, Lohnabstimmung, riconciliazione dei salari) - gross wages in the books against the wages declared to the AHV compensation fund, and the AHV/IV/EO and ALV contributions booked against the declared wages times the rates of the year (both sides). Use when an accountant compares the payroll accounts with the AHV wage declaration at the closing.
license: Apache-2.0
metadata:
  title: Payroll reconciliation with the AHV declaration
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "concordance des salaires salaires comptabilisés déclarés attestation de salaires AVS caisse de compensation cotisations sociales AVS AI APG AC écart, Lohnabstimmung verbuchte Löhne deklarierte Lohnsumme AHV-Lohnbescheinigung Ausgleichskasse Sozialversicherungsbeiträge AHV IV EO ALV Differenz, riconciliazione dei salari salari contabilizzati dichiarati attestazione salari AVS cassa di compensazione contributi sociali AVS AI IPG AD differenza, payroll reconciliation booked wages declared AHV wages compensation fund social contributions difference"
---

# Payroll reconciliation with the AHV declaration

Python compares the wages booked with the AHV wages declared, and the contributions booked
with the declared wages times the pinned AHV/IV/EO and ALV rates of the year (employee and
employer sides). An independent recount checks the amounts. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Give the expected contributions and each difference.
3. Say that administrative costs, family allowance, accident and pension contributions are
   not included, and that a difference is not always an error.
4. Do not give legal or accounting advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
