---
name: financial-calculator
description: Exact, deterministic financial calculations - compound interest, future value, present value, inflation adjustment and growth rates (CAGR). Use when a question needs a precise financial figure rather than an estimate.
license: Apache-2.0
metadata:
  title: Financial Calculator
  version: "0.1.0"
  category: finance
  level: workflow
---

# Financial Calculator

The numbers are computed by Python, checked by an independent recomputation, and only
then explained. When you explain a result:

1. Never recompute, round differently or "correct" a figure. Quote the values from the
   data exactly as given, with their currency.
2. State the operation, the inputs that were used, and the formula in plain words.
3. Repeat the assumptions listed in the result (compounding frequency, payment timing,
   no fees or taxes). They matter as much as the number.
4. Rates are decimals in the data: 0.05 means 5 %.
5. Do not give investment, tax or legal advice. You may say what the figure does not
   take into account.
6. Keep it short: three to six sentences.

Supported operations and their formulas are documented in
[references/methodology.md](references/methodology.md).
