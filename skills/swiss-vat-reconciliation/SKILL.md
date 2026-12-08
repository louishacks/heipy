---
name: swiss-vat-reconciliation
description: Yearly VAT reconciliation of a Swiss company (concordance TVA, Umsatzabstimmung und Vorsteuerabstimmung, riconciliazione IVA) - turnover, output tax and input tax in the books against the sum of the returns of the year, the differences, and the last return in which errors must be corrected (180 days after the year end, LTVA art. 72). Use when an accountant compares the ledger with the VAT returns at the closing.
license: Apache-2.0
metadata:
  title: VAT reconciliation
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "concordance TVA concordance annuelle chiffre d'affaires comptabilisé déclaré décomptes TVA impôt préalable écart formulaire 550 correction, Umsatzabstimmung Vorsteuerabstimmung MWST-Abstimmung Finalisierung Korrekturabrechnung verbucht deklariert Abrechnungen Differenz, riconciliazione IVA concordanza annuale cifra d'affari contabilizzata dichiarata rendiconti differenza correzione, VAT reconciliation annual reconciliation booked declared returns difference correction"
---

# VAT reconciliation

Python adds up the figures of the returns of the year and compares them with the books:
turnover (figure 200), output tax (399) and input tax (479). It gives each difference and
the date that decides in which return errors must be corrected (LTVA art. 72). An
independent recount checks the differences. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Give each comparison (booked, declared, difference) and the correction deadline.
3. Say that a difference is not always an error (exempt turnover, other income, timing).
4. Do not give tax advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
