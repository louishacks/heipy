---
name: swiss-annual-accounts
description: Balance sheet and income statement of a Swiss company from its trial balance export (balance de vérification, Saldenliste, bilancio di verifica) of Bexio, Abacus or any bookkeeping software - total assets, current and fixed assets, debts, equity, revenue, gross profit and the year's profit or loss, laid out as in the Code of Obligations (art. 959a and 959b). Use when an accountant or a company gives its account balances and asks for the annual accounts or one of their totals.
license: Apache-2.0
metadata:
  title: Annual accounts from a trial balance
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "bilan compte de résultat comptes annuels balance total du bilan bénéfice perte fonds propres fonds étrangers actif circulant, Bilanz Erfolgsrechnung Jahresrechnung Saldenliste Saldoliste Bilanzsumme Jahresgewinn Jahresergebnis Eigenkapital Fremdkapital Umlaufvermögen Anlagevermögen, bilancio conto economico conti annuali bilancio di verifica utile perdita capitale proprio capitale di terzi attivo circolante, balance sheet income statement annual accounts trial balance total assets profit loss equity"
---

# Annual accounts from a trial balance

Python reads the export (Swiss numbers, `;` or `,`), finds the account, label and balance
columns (or debit and credit), groups the accounts with the Swiss SME chart of accounts and
lays out the balance sheet (CO art. 959a) and the income statement by nature (CO art. 959b).
A trial balance that does not balance is refused. An independent recount by account class
checks the totals. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Answer the figure that was asked from `figures` (total assets, equity, profit...).
3. Repeat the assumptions: columns used, rows left out, accounts outside the chart groups.
4. Do not give accounting, tax or legal advice; do not move accounts between items yourself.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
