---
name: iban-check
description: Check an IBAN (format, length and mod-97 check digits) and name the bank behind it, check a BIC (SWIFT code), or find the Swiss bank of a clearing number (IID) in the SIX bank master. Tells whether a Swiss IBAN is a QR-IBAN. Use when someone asks whether an IBAN or BIC is valid or which bank an IBAN, BIC or clearing number belongs to.
license: Apache-2.0
metadata:
  title: IBAN and BIC Check
  version: "0.1.0"
  category: accounting
  level: workflow
  keywords: "IBAN valide vérifier BIC SWIFT numéro de clearing banque compte bancaire QR-IBAN, IBAN gültig prüfen BIC SWIFT Clearingnummer Clearing-Nummer Bank Bankkonto Kontonummer QR-IBAN, IBAN valido verificare BIC SWIFT numero di clearing banca conto bancario QR-IBAN, IBAN valid check BIC SWIFT clearing number bank account which bank"
---

# IBAN and BIC Check

`schwifty` checks the IBAN or BIC and finds the bank in the registries it ships (for
Switzerland, the SIX bank master); the check digits, the IID and the QR-IBAN range are
recomputed without it. When you answer:

1. Lead with the verdict (`display`). Quote IBANs, BICs and bank names exactly as given,
   character for character.
2. For an invalid IBAN, give the problem and say what to check. Never guess a corrected
   IBAN.
3. Say that a valid IBAN does not prove that the account exists or who holds it.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: two to four sentences.

## Filling the form

- `iban`: the IBAN exactly as written, with its spaces.
- `bic`: the BIC (8 or 11 characters).
- `clearing`: a Swiss clearing number / IID (3 to 5 digits), without an IBAN.

A full QR-bill check (reference, amount, addresses) is the `swiss-qr-bill` skill.
