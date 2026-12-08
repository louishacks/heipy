---
name: swiss-audit-requirement
description: Audit requirement of a Swiss company (contrôle ordinaire ou restreint, ordentliche oder eingeschränkte Revision, opting-out) - thresholds of art. 727 CO (balance sheet CHF 20 m, revenue CHF 40 m, 250 full-time jobs in two successive years) and opting out with at most 10 jobs (art. 727a CO). Use when someone asks whether their AG or GmbH must be audited.
license: Apache-2.0
metadata:
  title: Does my company need an audit?
  version: "0.1.0"
  category: business
  level: workflow
  keywords: "contrôle ordinaire contrôle restreint révision obligatoire organe de révision renonciation opting-out employés, ordentliche eingeschränkte Revision Revisionspflicht Revisionsstelle Opting-out Mitarbeitende, revisione ordinaria revisione limitata obbligo di revisione ufficio di revisione rinuncia opting-out dipendenti, ordinary limited audit audit requirement auditor opting out employees"
---

# Does my company need an audit?

Python counts the thresholds exceeded in each year; an independent recount checks them. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption and cite the sources in the data.
3. Quote the articles of the CO named in the sources.
4. Say that opting out needs the consent of all shareholders and an entry in the commercial register.
5. Do not give tax, legal or financial advice.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: three to six sentences.
