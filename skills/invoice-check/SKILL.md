---
name: invoice-check
description: Check a supplier invoice read from a PDF - Swiss VAT rates in force on its date, VAT = taxable amount x rate, lines and subtotal, subtotal + VAT = total, the supplier's UID / VAT number, the IBAN check digits and the Swiss QR Code of the payment part (payee, account, amount, reference, read by Python from the code itself). Use when someone uploads an invoice (facture, Rechnung, fattura) as a PDF and asks whether it is correct.
license: Apache-2.0
metadata:
  title: Is this invoice correct?
  version: "0.2.0"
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
5. When `qr_bill` is given, explain the payment part simply: who is paid (`creditor`),
   on which account, how much, with which reference, and the billing information (invoice
   number, date) when present. Name any difference between the QR code and the invoice
   (`qr_amount`, `qr_account`): the QR code is what the bank will pay.
6. Say that only the figures were checked, not whether the goods or services were
   delivered, and cite the sources in the data.
