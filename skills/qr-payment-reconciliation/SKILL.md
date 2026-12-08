---
name: qr-payment-reconciliation
description: Bank statement reconciliation for small companies - reads a camt.053 statement (XML file from the e-banking) and matches the incoming payments to QR-bill invoices by their reference, listing paid, partly paid, overpaid and open invoices and the credits without a known reference. Use when someone wants to know which invoices have been paid.
license: Apache-2.0
metadata:
  title: Which invoices have been paid?
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "rapprochement relevé bancaire camt factures payées encaissements référence QR, Kontoauszug Abgleich camt Rechnungen bezahlt Zahlungseingänge Referenz QR, riconciliazione estratto conto camt fatture pagate incassi riferimento QR, reconciliation bank statement camt invoices paid incoming payments reference"
---

# Which invoices have been paid?

The person uploads the camt.053 file of their e-banking and lists the open invoices
(reference and amount). Python reads the booked entries and matches every credit to an
invoice by its creditor reference only (QR reference or RF creditor reference; spaces are
ignored). A second computation sums the entry amounts of the file again.

When you answer:

1. Say how many invoices are paid, partly paid, overpaid and still open, with the
   `open_total`.
2. List the credits without a matching reference (`unmatched`) with date, amount, debtor
   and text: the person must check them by hand. Never guess which invoice they pay.
3. Say whether the balances are consistent (`balances_consistent`), and repeat every
   caveat.
4. Never suggest booking entries or sending reminders on your own.
