---
name: swiss-notice-period
description: Swiss notice period (délai de congé, Kündigungsfrist, termine di disdetta) of an employment - the last day of work after a resignation or a dismissal, in or after the probation period, with the legal notice (1, 2 or 3 months to the end of a month) or the agreed one, and the suspension by illness or accident (CO 336c). Use when someone asks until when their contract runs after notice.
license: Apache-2.0
metadata:
  title: Notice period - until when?
  version: "0.1.0"
  category: work
  level: workflow
---

# Swiss notice period

Python applies CO art. 335b (probation: 7 days), 335c (1, 2 or 3 months to the end of a
month by year of service) and 336c (protection periods when the employer gives notice),
counting the notice period back from the termination date as the Federal Supreme Court
does (BGE 134 III 354). An independent recomputation checks the end date. When you answer:

1. Lead with the last day of the employment (`display`), or say clearly that the notice is
   void when it was received during a protection period.
2. Give the notice period applied, the year of service and any suspended days.
3. Repeat the assumptions: agreements and collective labour agreements may differ; other
   protection periods (military service, pregnancy) are not computed.
4. Cite CO art. 335b, 335c, 336c. Do not give legal advice; a union, the cantonal labour
   inspectorate or a lawyer can check a specific case.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: three to six sentences.
