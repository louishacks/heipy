# Swiss territory reference

`peritus.territory` is a local, versioned copy of the official lists of Swiss cantons,
communes and postal codes, with the commune mutations since 1960. Skills and tools use it
instead of keeping their own canton lists. Nothing is fetched at run time.

## Data

Files in `src/peritus/data/territory/`, built by `scripts/territory_build.py`:

| File | Rows | Content |
|---|---|---|
| `cantons.json` | 26 | code, BFS number, BFS name, names in de/fr/it/en |
| `communes.csv` | 2,110 | BFS number, name, canton, district, BFS historical code |
| `localities.csv` | 5,719 | postal code (NPA/PLZ/NAP), suffix, locality, commune, canton, language, share of addresses |
| `mutations.csv` | 3,706 | commune mutations since 1960: date, former and new code and name |
| `manifest.json` | | sources, URLs, licences, retrieval date, SHA-256 of the downloaded files, row counts |

| Source | Institution | Licence |
|---|---|---|
| [Official commune register](https://www.agvchapp.bfs.admin.ch/) (state and mutations) | Federal Statistical Office (BFS/OFS) | opendata.swiss `terms_open` (free use, including commercial) |
| [Official directory of towns and cities with postal codes](https://data.geo.admin.ch/browser/index.html#/collections/ch.swisstopo-vd.ortschaftenverzeichnis_plz) | swisstopo | opendata.swiss `terms_open` (free use, including commercial) |

Licences were read on opendata.swiss on 2026-12-08 (datasets
`historisiertes-gemeindeverzeichnis-der-schweiz` and
`amtliches-ortschaftenverzeichnis-mit-postleitzahl-und-perimeter`). The canton names in
fr/it/en are a curated table in the build script (the register gives the official name
only, e.g. "Bern / Berne").

The directory of localities also lists Liechtenstein (canton empty) and a few areas that
belong to no commune (state forests, a *comunanza*); they are kept as they are.

## Updating

Communes merge every 1 January. Once a year, download the three files (the cloud sandbox
cannot reach admin.ch; a browser or PowerShell on a normal network can), then:

```
python scripts/territory_build.py <folder> <YYYY-MM-DD>
```

The folder holds `bfs_snapshot.csv`, `bfs_mutations.csv` and
`ortschaftenverzeichnis_plz_2056.csv.zip` (URLs in the script's docstring). Update the
counts in `tests/test_territory.py` and check the diff.

## Matching

Names are compared without case, accents or punctuation, with `St.`, `Saint`, `Sankt` and
`San` as one word. `search()` tries, in order: a canton name or code, a postal code (with
or without locality), a BFS number (`BFS 5586`), a commune or locality name (with the
usual names of the main towns in other languages: Genf, Sitten, Coire), a former commune;
close spellings (`difflib`, ratio 0.82 or more) only when nothing matches exactly, with a
score below 1.

## In skills

`skill.yaml` can declare inputs that name a canton (see [skill-format.md](skill-format.md#territory)):

```yaml
territory:
  canton: canton_code
```

The request's canton names, main towns and "postal code + locality" then fix the canton,
and the form shows canton names in the reader's language. Used by `swiss-working-days`,
`swiss-family-allowances` (codes) and `swiss-demographics` (BFS names, canton names only:
"population of Lausanne" must not become the population of Vaud).

Towns are a fixed list (`LEXICON_TOWNS`). Names that are common words or start other
names are left out: Zug (a train in German), Basel (starts Basel-Landschaft), Appenzell
(starts both half-cantons), Baden, Emmen.

The skill `swiss-commune-lookup` (tool `territory.lookup`) answers "which canton or
commune is this place or postal code in", gives BFS numbers and postal codes, and today's
commune of a former one.
