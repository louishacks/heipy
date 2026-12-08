---
name: swiss-gaap-fer-size
description: Whether a Swiss organisation may apply only the core Swiss GAAP FER (Kern-FER, Swiss GAAP RPC fondamentales) or must apply the other FER standards too - two of total assets CHF 10 million, revenue CHF 20 million and 50 full-time jobs not exceeded in two successive years - plus FER 30 for groups and FER 31 for listed companies. Use when an accountant asks which Swiss GAAP FER standards a company must apply given its size.
license: Apache-2.0
metadata:
  title: Core FER or full Swiss GAAP FER?
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "Swiss GAAP RPC fondamentales critères de taille petite organisation total du bilan chiffre d'affaires emplois à plein temps, Kern-FER Grössenkriterien kleine Organisation Bilanzsumme Umsatz Vollzeitstellen, Swiss GAAP FER fondamentali criteri di grandezza piccola organizzazione totale di bilancio cifra d'affari posti a tempo pieno, core FER size criteria small organisation total assets revenue full-time jobs"
---

# Core FER or full Swiss GAAP FER?

Python counts the size criteria of the Swiss GAAP FER foundation in each of the two years:
the core FER (framework and FER 1 to 6) may be applied when two of the three criteria are
not exceeded in both years; groups add FER 30, listed companies add FER 31 and may not keep
to the core FER. When you answer:

1. Lead with the result (`display`).
2. Give how many criteria are exceeded in each year.
3. Say that applying Swiss GAAP FER is a choice; the accounts under the CO stay required.
4. Do not give accounting or legal advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
