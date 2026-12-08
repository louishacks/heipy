---
name: swiss-closing-review
description: Closing review of a Swiss company's trial balance export (Bexio, Abacus or any bookkeeping software) - does it balance, unusual balances (cash or receivables in credit), large changes against the prior year, the bank account against the closing balance of a camt.053 bank statement, and the alarms of the Code of Obligations for capital loss (art. 725a) and over-indebtedness (art. 725b). Use when an accountant wants to check a trial balance before closing, or asks whether a company has lost half its capital or is over-indebted.
license: Apache-2.0
metadata:
  title: Check a trial balance before closing
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "contrôle de bouclement contrôler vérifier balance perte de capital surendettement 725a 725b écart relevé bancaire camt variation, Abschlusskontrolle prüfen Saldenliste Kapitalverlust Überschuldung Differenz Kontoauszug camt Veränderung Vorjahr, controllo chiusura verificare perdita di capitale eccedenza dei debiti differenza estratto conto camt variazione anno precedente, closing review check trial balance capital loss over-indebtedness bank statement difference change prior year"
---

# Check a trial balance before closing

Python reads the export, groups the accounts with the Swiss SME chart of accounts and runs
fixed checks, each with its source: balance of debit and credit, unusual balances, changes
against the prior year, the bank account against a camt.053 closing balance, capital loss
(CO art. 725a) and over-indebtedness (CO art. 725b). An independent recount by account
class checks the totals. When you answer:

1. Lead with the result (`display`): the number of critical findings and warnings.
2. List the critical findings first, with their amounts and sources exactly as given.
3. For a capital loss or over-indebtedness, say what the law asks of the board, as in the
   finding's message, and that a qualified person must confirm it.
4. Do not give accounting, tax or legal advice beyond the findings; do not add checks.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to eight sentences.
