---
name: swiss-vat
description: Swiss VAT (MWST, TVA, IVA) calculations with the official rates in force on a date - add or extract VAT, VAT due with the effective method or the net tax rate method (Saldosteuersatz, taux de la dette fiscale nette), comparison of both methods, and the registration threshold. Use for questions about Swiss VAT amounts and rates; a full return by the ESTV figures is swiss-vat-return.
license: Apache-2.0
metadata:
  title: Swiss VAT
  version: "0.1.0"
  category: accounting
  level: workflow
  keywords: "TVA taxe sur la valeur ajoutée taux réduit assujettissement facture, MWST Mehrwertsteuer Steuersatz Normalsatz Rechnung steuerpflichtig, IVA imposta sul valore aggiunto aliquota fattura assoggettamento, VAT value added tax"
---

# Swiss VAT

The rates and thresholds come from a pinned table of the official texts (LTVA, and the
ESTV ordinance on net tax rates), selected by date. The amounts are computed by Python
with exact decimals and checked by an independent recomputation. When you answer:

1. Lead with the `display` value and quote other amounts exactly as given, in CHF.
   Never recompute or round differently.
2. Say which rate was applied and for which date (`rates_used`, `date`). Rates are
   decimals in the data: 0.081 means 8.1 %.
3. Repeat the assumptions and notes of the result, in particular what was not checked
   (deductibility of input tax, special cases).
4. Cite the legal source from the rules (LTVA article, SR number) and its check date.
5. Do not give tax advice. You may say what the figure does not take into account.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: three to six sentences.

Operations, formulas and the rate table are in [references/rules.md](references/rules.md).
