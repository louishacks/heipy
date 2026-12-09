---
name: swiss-capital-loss
description: Capital loss (art. 725a CO) and over-indebtedness (art. 725b CO) of a Swiss AG, GmbH or cooperative from a few figures - share capital, statutory capital reserve, statutory retained earnings, total assets and debts. Use when someone asks whether their company has lost half of its capital or is over-indebted and gives the figures in a sentence; a whole trial balance goes to swiss-closing-review.
license: Apache-2.0
metadata:
  title: Has my company lost half of its capital?
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "perte de capital surendettement capital-actions capital social réserve légale actifs dettes fonds propres 725a 725b, Kapitalverlust Überschuldung Aktienkapital Stammkapital gesetzliche Kapitalreserve Gewinnreserve Aktiven Fremdkapital Eigenkapital, perdita di capitale eccedenza dei debiti capitale azionario capitale sociale riserva legale attivi debiti capitale proprio, capital loss over-indebtedness share capital statutory reserve assets debts equity"
---

# Has my company lost half of its capital?

Python computes equity (assets - debts) and compares it with half of share capital and
statutory reserves (CO art. 725a), and with zero (CO art. 725b); an independent recount with
fractions checks it. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given.
2. For a capital loss, say that the board must take measures to restore the company's
   finances (art. 725a CO); for over-indebtedness, that interim accounts are required and the
   court must be notified unless creditors subordinate their claims (art. 725b CO); a
   qualified person must confirm it.
3. Repeat the assumptions and cite the sources in the data.
4. Do not give accounting, tax or legal advice beyond this.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
