---
name: swiss-qr-bill
description: Swiss QR-bill (QR-Rechnung, QR-facture) - check the payment data of a QR-bill (IBAN or QR-IBAN, QR reference or Creditor Reference RF, amount, currency, structured addresses) and build the Swiss QR Code payload, or create a QR reference or Creditor Reference with its check digits. Use for questions about Swiss QR-bills, payment references or IBAN validity.
license: Apache-2.0
metadata:
  title: Swiss QR-bill
  version: "0.1.0"
  category: accounting
  level: workflow
  keywords: "facture QR bulletin de versement référence IBAN contrôle, QR-Rechnung Einzahlungsschein Referenz IBAN prüfen, fattura QR polizza di versamento riferimento IBAN verifica, invoice payment slip reference check"
---

# Swiss QR-bill

Every check is deterministic: check digits (IBAN mod 97, recursive mod 10 for the QR
reference, ISO 11649 for the Creditor Reference) and the rules of the Swiss Implementation
Guidelines 2.3 (structured addresses only since 2025-11-21). The payload is built by the
`qrbill` library, and every check digit is recomputed by independent code. When you answer:

1. Lead with the verdict (`display`) or, for a new reference, the formatted reference.
   Quote references, IBANs and amounts exactly as given, character for character.
2. For invalid data, list each failed check with its message and say what to correct.
   Never guess a corrected IBAN or reference.
3. Repeat the assumptions: data checks cannot tell whether an account exists or belongs
   to the creditor.
4. Do not reproduce the full payload unless asked; say that it is available.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
