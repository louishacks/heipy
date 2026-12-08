---
name: swiss-shareholder-loan-interest
description: Interest on loans between a Swiss company and its shareholders at the rates the ESTV accepts for tax (safe harbour, taux d'intérêt admis, steuerlich anerkannte Zinssätze, tassi d'interesse ammessi) - the minimum on a loan to a shareholder, the maximum on a shareholder's real estate or operating loan to the company, and the hidden distribution with its 35 % withholding tax when the agreed rate falls outside. Use when an accountant asks what interest to charge or pay on a shareholder loan (compte courant actionnaire, Aktionärsdarlehen, prestito dell'azionista).
license: Apache-2.0
metadata:
  title: Interest on shareholder loans (ESTV safe harbour)
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "taux d'intérêt admis safe harbour prêt actionnaire compte courant actionnaire intérêt minimum maximum prestation appréciable en argent distribution dissimulée, steuerlich anerkannte Zinssätze Aktionärsdarlehen Kontokorrent Aktionär Darlehen Zins Mindestzins Höchstzins geldwerte Leistung verdeckte Gewinnausschüttung, tassi d'interesse ammessi prestito azionista conto corrente azionista interesse minimo massimo prestazione valutabile in denaro distribuzione dissimulata, safe harbour shareholder loan interest minimum maximum hidden distribution"
---

# Interest on shareholder loans (ESTV safe harbour)

Python applies the ESTV circular of the year (only 2026 is pinned) by tier with exact
fractions: the minimum on a loan to a shareholder, the maximum on a loan from a shareholder
(real estate: up to 2/3 of the market value and the rest; operating loans: up to CHF 1
million and above). When an agreed rate is given, the shortfall or excess is a hidden
distribution with 35 % withholding tax. An independent recount checks the interest. When
you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Say whether it is a minimum or a maximum, and give the hidden distribution and the
   withholding tax when there is one.
3. Repeat the assumptions; the safe harbour rates are a tax practice, a higher rate may be
   justified by a comparison with third parties.
4. Do not give tax advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
