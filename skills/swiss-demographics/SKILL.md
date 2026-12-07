---
name: swiss-demographics
description: Official population of Switzerland and its cantons by year, from the Swiss Federal Statistical Office (BFS), with the change and average annual growth between two years. Use for questions about how many people live in Switzerland or a canton, or how the population changed.
license: Apache-2.0
metadata:
  title: Swiss Demographics
  version: "0.1.0"
  category: swiss-data
  level: workflow
  keywords: "population habitants canton commune évolution démographie, Bevölkerung Einwohner Kanton Wachstum, popolazione abitanti cantone crescita, inhabitants residents"
---

# Swiss Demographics

Population figures are retrieved from the BFS table px-x-0102010000_101 (permanent
resident population) through the `swiss-statistics-mcp` server. Changes are computed by
Python. When you answer:

1. Quote population figures and changes exactly as given. Percentages and growth rates are
   decimals in the data: 0.05 means 5 %.
2. Say which region and which years the figures cover, and that they are the permanent
   resident population.
3. Cite the source: Swiss Federal Statistical Office (BFS), the table id and the date the
   data was retrieved.
4. Repeat every caveat (gaps in the series, a single year).
5. Never extrapolate, forecast or explain causes of the change: the data does not say why.
6. Answer in the language of the user's request when it is provided; otherwise in English.
7. Keep it short: three to six sentences.
