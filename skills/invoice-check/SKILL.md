---
name: invoice-check
description: Check a supplier invoice read from a PDF - Swiss VAT rates in force on its date, VAT = taxable amount x rate, lines and subtotal, subtotal + VAT = total, the supplier's UID / VAT number and the IBAN check digits. Use when someone uploads an invoice (facture, Rechnung, fattura) as a PDF and asks whether it is correct.
license: Apache-2.0
metadata:
  title: Is this invoice correct?
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "facture PDF vérifier contrôler TVA total sous-total IDE IBAN fournisseur, Rechnung PDF prüfen kontrollieren MWST Total Zwischentotal UID IBAN Lieferant, fattura PDF verificare controllare IVA totale subtotale IDI IBAN fornitore, invoice PDF check VAT total"
---

# Is this invoice correct?

The amounts come from the invoice (each with the page where it was found) and the person
confirms them; Python only recomputes. When you explain the result:

1. Lead with the verdict: `all_ok`, or the number of `issues`.
2. Quote each check's message as given. Never recompute or round differently.
3. A rate that is not in force on the invoice date (`invalid`) is the most important issue:
   name the rates in force (`rates_in_force`).
4. A difference of up to 5 centimes is accepted (rounding to 0.05).
5. Say that only the figures were checked, not whether the goods or services were
   delivered, and cite the sources in the data.
