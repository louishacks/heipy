---
name: swiss-law-lookup
description: Exact text of an article of the Swiss Civil Code (CC, ZGB, SR 210), Code of Obligations (CO, OR, SR 220) or Criminal Code (CP, StGB, SR 311.0), in French, German or Italian, from the consolidated version published on Fedlex. Use when the user names an article, for example "art. 335c CO" or "Art. 8 ZGB", or asks what it says.
license: Apache-2.0
metadata:
  title: Swiss Law Lookup
  version: "0.1.0"
  category: law
  level: workflow
  keywords: "article loi code civil code des obligations code pénal texte, Artikel Gesetz Zivilgesetzbuch Obligationenrecht Strafgesetzbuch Wortlaut, articolo legge codice civile codice delle obbligazioni codice penale testo, article law code text"
---

# Swiss Law Lookup

The article is read word for word from a pinned snapshot of the consolidated text on
Fedlex; nothing is paraphrased by code. When you answer:

1. Quote the article text exactly as given, paragraph by paragraph, in quotation marks.
   Never change, complete or shorten a quoted sentence.
2. Give the citation (`citation`), the marginal note (`title`) when there is one, the
   consolidated version's date (`consolidation`) and the Fedlex link (`url`).
3. If `repealed` is true, say that the article is repealed and quote nothing.
4. You may restate the text in plain words after the quote, but say that it is a summary.
   Do not apply the article to the user's situation and do not cite other articles.
5. Say that this is the text of the law, not legal advice: contracts, collective
   agreements, other laws and case law can matter.
6. Answer in the language of the user's request when it is provided; otherwise in English.
