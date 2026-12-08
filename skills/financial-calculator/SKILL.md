---
name: financial-calculator
description: Exact, deterministic financial calculations - compound interest with any compounding (yearly, quarterly, monthly), future value, present value (how much to invest today), inflation adjustment, growth rates (CAGR) and the regular payment needed, for example what an amount or savings of a fixed amount per month will be worth after some years, how much to save per month to reach a savings goal, or the fixed monthly instalment of a loan or credit (mensualité de crédit, Kreditrate, rata del prestito). Use when a question needs a precise financial figure rather than an estimate.
license: Apache-2.0
metadata:
  title: Financial Calculator
  version: "0.3.0"
  category: finance
  level: workflow
  keywords: "intérêts composés capital épargne placement valeur future inflation rendement taux croissance, Zinseszins Kapital sparen Anlage Endwert Teuerung Rendite Zins Wachstum, interesse composto capitale risparmio investimento valore futuro inflazione rendimento crescita, crédit prêt mensualité trimestriel, Kredit Darlehen Monatsrate vierteljährlich verzinst, prestito credito rata trimestrale, loan credit instalment quarterly savings investment interest, valeur actuelle actualiser taux d'actualisation pouvoir d'achat futur versement, Barwert abzinsen Diskontsatz Kaufkraft künftig einzahlen Einzahlung, valore attuale attualizzare tasso di sconto potere d'acquisto futuro versamento, present value discount rate future purchasing power deposit, combien à la fin au bout de ans devient pour cent, am Ende nach Jahren wird Prozent, alla fine dopo anni diventa per cento, at the end after years become percent"
---

# Financial Calculator

The numbers are computed by Python, checked by an independent recomputation, and only
then explained. When you explain a result:

1. Never recompute, round differently or "correct" a figure. Lead with the `display`
   value (already formatted, e.g. "CHF 26'532.98" or "0.91 %") and quote other values
   from the data exactly as given, with their currency.
2. State the operation, the inputs that were used, and the formula in plain words.
3. Repeat the assumptions listed in the result (compounding frequency, payment timing,
   no fees or taxes). They matter as much as the number.
4. Rates are decimals in the data: 0.05 means 5 %. A growth rate can describe any
   quantity (population, prices, revenue): describe it with the words of the request,
   not as an "investment", unless the request is about one.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Do not give investment, tax or legal advice. You may say what the figure does not
   take into account.
7. Keep it short: three to six sentences.

Supported operations and their formulas are documented in
[references/methodology.md](references/methodology.md).
