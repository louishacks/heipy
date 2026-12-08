---
name: audit-analytical-review
description: Analytical review for an audit or a review of Swiss annual accounts (revue analytique, analytische Prüfungshandlungen, revisione analitica) from a trial balance with the prior year - current ratio, equity ratio, gross and net margin, personnel expenses, days of sales outstanding for both years, and the accounts whose change reaches the threshold the auditor sets from the materiality. Use when an auditor or a fiduciary asks which balances moved materially or for the key ratios of two years.
license: Apache-2.0
metadata:
  title: Analytical review of a trial balance
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "revue analytique révision contrôle restreint ratios indicateurs liquidité degré de financement propre marge délai de recouvrement seuil de signification, analytische Prüfungshandlungen Revision eingeschränkte Revision Kennzahlen Liquiditätsgrad Eigenfinanzierungsgrad Marge Debitorenfrist Wesentlichkeit Schwelle, revisione analitica revisione limitata indici liquidità grado di autofinanziamento margine durata dei crediti significatività soglia, analytical review audit limited review ratios liquidity equity ratio margin days sales outstanding materiality threshold"
---

# Analytical review of a trial balance

Python reads the export with its prior-year column, computes the ratios of both years and
lists the accounts whose change reaches the auditor's threshold, largest first. An
independent recount checks the changes. When you answer:

1. Lead with the result (`display`) and quote every amount and ratio exactly as given.
2. Name the largest changes from `variations` and the ratios that moved most.
3. Say that a change or a ratio is a pointer for the audit, not a finding; never conclude
   that the accounts are wrong.
4. Do not give audit opinions or accounting advice.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
