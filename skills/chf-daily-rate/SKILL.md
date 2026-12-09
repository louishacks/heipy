---
name: chf-daily-rate
description: Daily exchange rate of the Swiss franc against about 30 currencies (EUR, USD, GBP, JPY and more) on a given day, from the ECB euro reference rates, and the conversion of an amount to or from CHF. Use for the rate of a specific day or to convert an amount at that day's rate; not for annual averages or long-term changes.
license: Apache-2.0
metadata:
  title: CHF Daily Exchange Rate
  version: "0.1.0"
  category: swiss-data
  level: workflow
  keywords: "cours du jour taux de change franc euro dollar convertir conversion devise date, Tageskurs Wechselkurs Franken Euro Dollar umrechnen Devisenkurs Datum, cambio del giorno tasso di cambio franco euro dollaro convertire valuta data, daily exchange rate convert currency"
---

# CHF Daily Exchange Rate

The European Central Bank (ECB) publishes a reference rate of about 30 currencies against
the euro on every TARGET working day, around 16:00 CET. Python retrieves the rates of the
days up to the requested date and computes the franc's cross rate:
CHF per unit = (CHF per EUR) / (currency per EUR), both of the same day. When there is no
rate on the requested day (weekend, holiday, before 16:00), the last earlier rate is used.

When you answer:

1. Quote the rate exactly as given ("CHF per 1 USD"), with the day of the rate. If the
   day used differs from the requested one, say so.
2. Quote a converted amount exactly as given, in its currency.
3. Say that this is a reference rate computed from ECB data, not an official Swiss rate:
   for VAT and customs the daily rates of the Federal Office for Customs and Border
   Security (BAZG) apply, and banks add a margin.
4. Cite the source: "Source: ECB statistics", with the retrieval date.
5. Never forecast and never give investment advice.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: two to five sentences.
