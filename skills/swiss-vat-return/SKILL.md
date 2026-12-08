---
name: swiss-vat-return
description: Swiss VAT return with the effective method (décompte TVA, MWST-Abrechnung, rendiconto IVA) by the ESTV form figures - turnover 200, deductions 220 to 289, taxable turnover 299, tax at each rate 303, 313, 343, acquisition tax 383, total tax 399, input tax 400 and 405, corrections 410 to 420, total 479 and the amount payable 500 or the credit 510, with the payment due date. Use when an accountant gives the figures of a quarter or semester and asks what the return shows or how much VAT to pay.
license: Apache-2.0
metadata:
  title: VAT return (effective method)
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "décompte TVA décompte trimestriel chiffre d'affaires imposable impôt préalable montant à payer solde en faveur chiffre 200 299 399 479 500 510 méthode effective, MWST-Abrechnung Abrechnung Quartalsabrechnung steuerbarer Umsatz Vorsteuer zu bezahlender Betrag Guthaben Ziffer effektive Methode, rendiconto IVA rendiconto trimestrale cifra d'affari imponibile imposta precedente importo da pagare saldo a favore cifra metodo effettivo, VAT return quarterly return taxable turnover input tax amount payable credit figure effective method"
---

# VAT return (effective method)

Python fills the return by the ESTV form figures with exact fractions, the rates of the
period from the pinned VAT table (LTVA art. 25); a period that straddles a rate change is
refused. The taxable turnover (299) must equal the turnover split by rate; a difference is
reported. An independent sum checks the amount payable. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Name the figures that matter (299, 399, 479, 500 or 510) from `lines` and the payment
   due date.
3. Repeat the assumptions, in particular whether the amounts include the VAT.
4. Do not give tax advice; the person files the return on the ESTV portal.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
