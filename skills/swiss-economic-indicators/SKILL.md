---
name: swiss-economic-indicators
description: Swiss economic indicators by year - inflation (consumer price index), registered unemployment rate, real GDP growth and nominal GDP - from official statistics published on the SNB data portal. Use for questions about Swiss inflation, unemployment, economic growth or GDP over the years.
license: Apache-2.0
metadata:
  title: Swiss Economic Indicators
  version: "0.2.0"
  category: swiss-data
  level: workflow
  keywords: "inflation renchérissement chômage PIB croissance économie, Teuerung Inflation Arbeitslosenquote Arbeitslosigkeit BIP Bruttoinlandprodukt Wirtschaftswachstum, inflazione disoccupazione PIL prodotto interno lordo crescita economia, unemployment GDP economy, Jahresteuerung Landesindex der Konsumentenpreise LIK, indice des prix à la consommation IPC renchérissement annuel, indice dei prezzi al consumo IPC rincaro annuo, consumer price index CPI annual inflation"
---

# Swiss Economic Indicators

Monthly or quarterly values are retrieved from the SNB data portal: the CPI of the BFS
(cube `plkopr`, through `swiss-snb-mcp`), and the SECO unemployment rate (`amarbma`) and
GDP (`gdprpq` real, `gdpap` nominal) through the portal's API. Annual figures are computed
by Python. When you answer:

1. Use the `headline` of the result: for `change`, report the yearly changes (inflation,
   real GDP growth); for `value`, report the annual values (unemployment rate, GDP in CHF).
   Changes are decimals in the data: 0.021 means 2.1 %. The unemployment rate is already
   in percent.
2. Quote figures exactly as given and say how they are computed (the `method` and the
   measure): annual mean of the months, or sum of the quarters.
3. Cite the source: the producer (BFS or SECO), the SNB data portal, the cube id and the
   retrieval date.
4. Official annual figures are rounded to one decimal and can differ slightly from figures
   computed from seasonally adjusted quarters; say so for GDP. Repeat every caveat.
5. Never forecast and never explain causes: the data does not say why.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: three to six sentences.
