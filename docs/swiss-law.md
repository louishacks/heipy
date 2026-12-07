# Swiss codes: Civil Code, Code of Obligations, Criminal Code

Peritus ships the text of three federal codes as a cited source:

| Code | SR | Abbreviations | Consolidated version | Article numbers |
|---|---|---|---|---|
| Civil Code | 210 | CC, ZGB | 2026-07-01 | 1,160 |
| Code of Obligations | 220 | CO, OR | 2026-10-01 | 1,644 |
| Criminal Code | 311.0 | CP, StGB | 2026-11-01 | 514 |

In French, German and Italian (the three official languages published as XML on Fedlex).
"Article numbers" counts each number once, including repealed articles and each number of a
repealed range (art. 135-149 CC gives 15).

## What it is for

- **Exact quotes.** `peritus.law.article(code, number, language)` and the tool `law.article`
  return an article word for word, with its marginal note, the consolidation date and the
  Fedlex link (`…/eli/cc/27/317_321_377/fr#art_335_c`). The value is `retrieved`; its
  `Source` names SR, version and licence. The skill `swiss-law-lookup` wraps the tool.
- **Citation check.** `peritus.law.citations(text)` finds references such as "art. 335c CO",
  "Art. 8 ZGB", "Art. 97 Abs. 1 lit. a StGB" or "art. 268a bis CC". The number check of
  generated text (`peritus.grounding`) no longer reads the article number of an existing
  citation as a figure, and it refuses a citation of an article that does not exist or is
  repealed, exactly like an invented figure (one rewrite, then the step fails). Citations of
  other laws (LTVA, LAVS…) are not checked yet: their numbers still need to be in the data.

The law text is never interpreted by code. Applying an article to a case is advice and stays
out of the deterministic core; the skill's instructions forbid it.

## Where the text comes from

1. The consolidated versions in force on 2026-12-07 were found through the Fedlex SPARQL
   endpoint (`jolux:Consolidation`, latest `dateApplicability` on or before that day) and
   downloaded from the Fedlex filestore as Akoma Ntoso XML on 2026-12-07 at 22:19 UTC, on
   Louis's PC (the cloud sandbox cannot reach admin.ch).
2. `scripts/fedlex_extract.py <folder>` checks each file's SHA-256 against the download
   manifest, keeps the main articles, drops footnotes, keeps paragraphs and list items
   apart, marks repealed articles, and writes `src/peritus/data/law/<sr>_<lang>.json.gz`
   (about 1.7 MB for the nine files). The output is deterministic (gzip without timestamp).
   Each snapshot records the title, ELI, consolidation date, download URL, SHA-256,
   retrieval time and licence.

The XML files themselves are not committed (13 MB); the SHA-256 in each snapshot
identifies them.

## Licence

Laws are official texts and are not protected by copyright (art. 5 LDA/URG). Fedlex is the
official publication; the snapshot is a copy for convenience and says so in every source.

## Updating

The CO and CC change several times a year, the CP too. To update: download the new
consolidations the same way, run the extractor, run the tests (the counts and dates in
`tests/test_law.py` will need the new values), and commit the new snapshots. A citation of an
article added after the snapshot date is refused until then.

## Limits

- Only the current consolidation is included: the text in force on an earlier date is
  not available yet.
- Transitional and final provisions (for example the CC's final title, whose numbers repeat
  those of the main text) are left out.
- Search by topic ("which article covers notice periods?") is not built. It is the next step:
  Python proposes candidate articles from their marginal notes, the model chooses, and the
  citation check guards the answer.
