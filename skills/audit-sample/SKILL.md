---
name: audit-sample
description: Monetary unit sample for an audit (échantillonnage en unités monétaires, Monetary Unit Sampling, campionamento per unità monetaria) from a list of items such as open receivables or payables - sample size from the book value, the tolerable misstatement and the confidence level, sampling interval and the items selected from a seeded random start, so that the selection can be repeated. Use when an auditor asks how many items to test and which ones.
license: Apache-2.0
metadata:
  title: Monetary unit sample
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "échantillon échantillonnage unités monétaires erreur tolérable niveau de confiance intervalle débiteurs à confirmer circularisation révision, Stichprobe Stichprobenprüfung Monetary Unit Sampling tolerierbarer Fehler Konfidenzniveau Intervall Saldobestätigung Debitoren Revision, campione campionamento unità monetaria errore tollerabile livello di confidenza intervallo conferma dei saldi revisione, sample sampling monetary unit tolerable misstatement confidence interval confirmation audit"
---

# Monetary unit sample

Python adds up the book value, computes the sample size with no expected error (Poisson
factor 2.31 at 90 %, 3.00 at 95 %), the interval, and selects the items holding a selection
point from a random start drawn with the seed given. Another code path recomputes the size
and checks each selected item. When you answer:

1. Lead with the result (`display`), the sample size and the interval, quoted exactly.
2. List the selected items from `sample` (row and amount).
3. Say that the seed makes the selection repeatable and that the tolerable misstatement
   comes from the auditor's materiality.
4. Do not give audit opinions.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
