---
name: swiss-closing-entries
description: Year-end closing entries of a Swiss company - accruals and deferrals (actifs et passifs transitoires, aktive und passive Rechnungsabgrenzung, ratei e risconti) by days with 30-day months, the delcredere (ducroire, Delkredere) on receivables at the rates given, and the provision for taxes at a given effective rate - with the booking (debit, credit) in the Swiss SME chart of accounts. Use when an accountant asks how much to accrue, defer or provide at the closing date.
license: Apache-2.0
metadata:
  title: Closing entries
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "transitoire transitoires actifs transitoires passifs transitoires charges payées d'avance charges à payer produits reçus d'avance produits à recevoir ducroire provision pour impôts provisions pour impôts écriture de clôture clôture, Rechnungsabgrenzung transitorische Aktiven Passiven aktive passive vorausbezahlt Aufwand Ertrag abgrenzen Abgrenzung Delkredere Steuerrückstellung Rückstellung Steuern Abschlussbuchung, ratei risconti risconto rateo attivi passivi delcredere accantonamento accantonare imposte scrittura di chiusura, accrual accrued expense prepaid expense deferred income accrued income delcredere tax provision closing entry"
---

# Closing entries

Python computes the entry with exact fractions: the share of the period that belongs to the
other financial year by days with 30-day months (30/360), the delcredere at the rates the
person gives (they differ by canton and are never assumed), the tax provision at the
effective rate the person gives (Heipy does not compute profit tax). An independent
recount checks the amount. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Give the booking from `entry` (debit, credit, amount) and repeat the assumptions.
3. If the person did not give a rate, ask for it; do not suggest one.
4. Do not give tax, legal or accounting advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
