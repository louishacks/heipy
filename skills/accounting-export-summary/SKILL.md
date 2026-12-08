---
name: accounting-export-summary
description: Summary of an accounting or bank statement export in CSV (export comptable, relevé bancaire, Buchhaltungsexport, Kontoauszug, estratto conto) - inflows, outflows and net per month and per category or account, with the columns found by name in four languages and sums in decimals. Use when a small company wants to understand its bookings or bank movements month by month.
license: Apache-2.0
metadata:
  title: My accounts month by month
  version: "0.1.0"
  category: business
  level: workflow
---

# My accounts month by month

Python reads the CSV (Swiss numbers, `;` or `,`), finds the date, amount (or debit and
credit) and category columns, and adds the bookings with decimals; an independent recount
checks that the monthly lines add up to every booking. When you answer:

1. Lead with the result (`display`): inflows, outflows and net; quote amounts exactly.
2. Name the months with the largest outflows and the largest categories from the data.
3. Say which columns were used and how many rows were left out, if any.
4. Do not give accounting or tax advice; do not classify bookings yourself.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
