---
name: swiss-payment-order
description: Payment file for the e-banking - turns a list of payments (payee, IBAN or QR-IBAN, amount, QR or RF reference or message) into an ISO 20022 pain.001 file to upload and sign in the e-banking. Domestic transfers in CHF or EUR to Swiss and Liechtenstein accounts. Use when a company wants to pay several invoices at once.
license: Apache-2.0
metadata:
  title: Pay several invoices at once
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "ordre de paiement fichier pain.001 virements payer factures e-banking, Zahlungsauftrag Zahlungsdatei pain.001 Überweisungen Rechnungen bezahlen E-Banking, ordine di pagamento file pain.001 bonifici pagare fatture e-banking, payment order file pain.001 transfers pay invoices e-banking"
---

# Pay several invoices at once

Python checks every IBAN (checksum, CH or LI), every QR reference (mod 10) and Creditor
Reference (ISO 11649), and the QR-IBAN / QR reference pairing, then writes an ISO 20022
pain.001.001.09 file with one payment group per currency. A second step reads the file
back and compares every transfer with the request.

When you answer:

1. Give the number of transfers, the control sum per currency and the execution date.
2. Say that the file must be uploaded, checked and signed in the e-banking: nothing is
   paid from here, and the bank validates the file against the Swiss Payment Standards.
3. Repeat every caveat (domestic transfers only).
4. Never change an IBAN, a reference or an amount: if one is refused, say which and why.
