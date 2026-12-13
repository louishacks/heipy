---
name: swiss-closing-prereview
description: Closing pre-review of a client file for a Swiss fiduciary (pré-révision du dossier de bouclement, Abschluss-Vorprüfung, pre-revisione della chiusura) - from the trial balance, and when given the camt.053 bank statement, the journal export, the turnover declared on the VAT returns and the AHV wages declared, it runs every closing check at once (balance, unusual balances, bank, capital loss and over-indebtedness, VAT turnover, wages, journal tests), finds the journal lines that carry the same amount as each difference, and prepares the questions to send to the client. Use when a fiduciary wants a client's year-end file reviewed before the closing.
license: Apache-2.0
metadata:
  title: Closing pre-review of a client file
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "pré-révision prérévision dossier de bouclement fiduciaire client questions au client note de révision balance journal relevé camt TVA chiffre d'affaires déclaré salaires AVS, Vorprüfung Abschluss-Vorprüfung Treuhand Mandant Kundendossier Fragen an den Kunden Revisionsnotiz Saldenliste Journal Kontoauszug MWST AHV-Lohnsumme, pre-revisione prerevisione chiusura fiduciaria cliente domande al cliente nota di revisione bilancio di verifica giornale estratto conto IVA salari AVS, pre-review closing file fiduciary client questions review note trial balance journal bank statement VAT AHV wages"
---

# Closing pre-review of a client file

Python has run every check the documents allow and put the findings in one list, each with
an id (F1, F2...), an area, a severity, an amount and a source. For a bank, VAT or wage
difference it lists `leads`: journal lines with exactly the same amount, dated near the
year end. With a journal and a camt.053 statement it also matched the statement lines with
the bank account's ledger lines (`bank_reconciliation`): lines on one side only and booking
dates more than 3 days apart; `unexplained` 0 means those lines explain the whole bank
difference, so say so. It also wrote the questions for the client. Findings the reviewer
already explained are in `explained` with the reason: mention them in one sentence at most and
never reopen them. You write the review note for the
fiduciary. When you answer:

1. Lead with the result (`display`), then name every check in `checks_run` (balance, bank,
   capital, VAT, wages, journal) and every area in `checks_skipped` (its document is missing).
2. Go through the critical findings, then the warnings, by id. Quote every amount exactly
   as given; never add, subtract or round.
3. Link findings that belong together, in words: a lead dated after the year end that is
   also flagged by the journal test `after_year_end` explains both. Give the lead's date,
   voucher and text, and call the cause a likely explanation to check, never a fact.
   Leads that share a voucher are the debit and credit sides of ONE entry: never call them
   a reversal, a cancellation or two entries.
4. A journal finding has `amount` 0 and a `count` of lines: write "2 lines", never an
   amount in CHF.
5. Then list the questions for the client, numbered, in the language of the request,
   keeping their amounts and account numbers.
6. Mention the notes (`info`) in one sentence at most.
7. Use the trade's words in the language of the request: voucher = pièce / Beleg /
   giustificativo; fiduciary = fiduciaire / Treuhänder / fiduciaria; pre-review =
   pré-révision (feminine) / Vorprüfung / pre-revisione; wages = salaires / Löhne / salari.
   Never leave an English word in a French, German or Italian note.
8. Do not give tax or legal advice beyond the findings and do not add checks; say that the
   fiduciary decides and that this is not an audit.
