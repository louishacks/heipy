---
name: audit-journal-tests
description: Tests of a general journal export for an audit (tests du journal, Journalprüfung, test del giornale) - duplicate lines, round amounts, entries on weekends or after the year end, gaps in voucher numbers, amounts just below an approval limit, and the first digits against Benford's law with Nigrini's conformity ranges. Use when an auditor or a fiduciary gives a journal or general ledger export (Bexio, Abacus...) and asks which entries look unusual.
license: Apache-2.0
metadata:
  title: Journal tests (duplicates, round amounts, Benford)
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "journal grand livre doublons montants ronds week-end pièces manquantes numérotation loi de Benford limite de visa révision, Journal Buchungsjournal Hauptbuch Duplikate doppelte Buchungen runde Beträge Wochenende Belegnummern Lücken Benford Visumsgrenze Revision, giornale libro giornale libro mastro duplicati importi tondi fine settimana numerazione giustificativi Benford limite di firma revisione, journal general ledger duplicates round amounts weekend voucher gaps Benford approval limit audit"
---

# Journal tests (duplicates, round amounts, Benford)

Python reads the journal export (date, account, amount or debit and credit, text,
voucher) and runs each test; Benford's law is tested on the first digits of amounts of 10
or more with the mean absolute deviation. Other code paths recount each test. When you
answer:

1. Lead with the result (`display`) and give the count of each test from `tests`.
2. Quote the examples exactly as given (row, date, account, amount).
3. Say that a flagged entry is a pointer for the audit, not an error, and that the
   Benford test needs many entries (see the assumptions).
4. Do not give audit opinions.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
