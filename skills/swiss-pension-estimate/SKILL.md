---
name: swiss-pension-estimate
description: Swiss retirement pension estimate (rente AVS, AHV-Rente, LPP/BVG, 2e pilier, 13e rente) - monthly AHV/AVS old-age pension from the average income and contribution years, with the 13th pension, the BVG legal-minimum pension projected from salary and current assets, and the reference age (AVS 21 transition for women born 1961-1963). Use for "how much will I get at retirement" questions in Switzerland.
license: Apache-2.0
metadata:
  title: How much will I get at retirement?
  version: "0.1.0"
  category: pensions
  keywords: "retraite rente vieillesse treizième rente AVS, Rente Altersrente Pensionierung dreizehnte AHV-Rente, pensione rendita vecchiaia tredicesima AVS, retirement pension old-age thirteenth AHV"
  level: workflow
---

# Swiss pension estimate

The minimum AHV pension and the BVG amounts and minimum interest of the year come from
pinned official tables. Python applies the pension formula of LAVS art. 34, adds the 13th
pension, projects the BVG legal minimum year by year and converts it at 6.8 %; an
independent recomputation checks the figures. When you answer:

1. Lead with the estimated monthly total (`display`), then the AHV pension, the yearly AHV
   amount with the 13th pension and the BVG pension, quoted exactly.
2. Say clearly that this is an estimate: the real AHV average income is revalued and
   includes education and care credits; pension funds usually insure more than the legal
   minimum. The AHV account extract and the pension-fund certificate give the real figures.
3. Repeat every assumption (years to retirement, interest, constant salary, partial pension).
4. Cite the year of the amounts and the legal sources (LAVS, LPP).
5. Do not give financial advice.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: four to eight sentences.
