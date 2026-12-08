---
name: swiss-legal-forms
description: Facts of the Swiss legal forms for a new business (raison individuelle, Sàrl, SA; Einzelfirma, GmbH, AG; ditta individuale, Sagl, SA) - minimum capital, liability, commercial register, public deed and taxation, and which forms the founders and capital allow, from the Code of Obligations. No recommendation. Use when someone asks which legal form they could choose.
license: Apache-2.0
metadata:
  title: Sole proprietorship, GmbH or AG?
  version: "0.1.0"
  category: business
  level: workflow
---

# Sole proprietorship, GmbH or AG?

Python checks the conditions of each form from the Code of Obligations; an independent recount checks the forms possible. The result states facts, never a recommendation. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Repeat every assumption and cite the sources in the data.
3. Do not recommend a form: present the facts and suggest a fiduciary for the choice.
4. Cite the CO articles given for each form.
5. Do not give tax, legal or financial advice.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: three to six sentences.
