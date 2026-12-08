"""Build the Swiss territory reference read by `peritus.territory` (src/peritus/data/territory/).

Usage:
    python scripts/territory_build.py <folder with the downloaded files> <retrieval date>

The folder holds, unchanged, the three files downloaded from the official sources:

- `bfs_snapshot.csv`: BFS official commune register, state on the retrieval date
  https://www.agvchapp.bfs.admin.ch/api/communes/snapshot?date=DD-MM-YYYY
- `bfs_mutations.csv`: BFS commune mutations since 1960
  https://www.agvchapp.bfs.admin.ch/api/communes/mutations?startPeriod=01-01-1960&endPeriod=DD-MM-YYYY&includeTerritoryExchange=false
- `ortschaftenverzeichnis_plz_2056.csv.zip`: swisstopo official directory of localities
  with postal codes, https://data.geo.admin.ch/ch.swisstopo-vd.ortschaftenverzeichnis_plz/
  ortschaftenverzeichnis_plz/ortschaftenverzeichnis_plz_2056.csv.zip

Canton names in English, French, German and Italian are not in these files; they are the
table `CANTON_NAMES` below. The script is deterministic: the same input gives the same
output bytes. It writes communes.csv, localities.csv, mutations.csv, cantons.json and
manifest.json (sources, licences, SHA-256 of the input files, row counts).
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "peritus" / "data" / "territory"

# code: (de, fr, it, en). Names as used by the Federal Chancellery (TERMDAT) and the
# cantons' own sites; checked against the canton labels of the skills' translations.
CANTON_NAMES = {
    "ZH": ("Zürich", "Zurich", "Zurigo", "Zurich"),
    "BE": ("Bern", "Berne", "Berna", "Bern"),
    "LU": ("Luzern", "Lucerne", "Lucerna", "Lucerne"),
    "UR": ("Uri", "Uri", "Uri", "Uri"),
    "SZ": ("Schwyz", "Schwytz", "Svitto", "Schwyz"),
    "OW": ("Obwalden", "Obwald", "Obvaldo", "Obwalden"),
    "NW": ("Nidwalden", "Nidwald", "Nidvaldo", "Nidwalden"),
    "GL": ("Glarus", "Glaris", "Glarona", "Glarus"),
    "ZG": ("Zug", "Zoug", "Zugo", "Zug"),
    "FR": ("Freiburg", "Fribourg", "Friburgo", "Fribourg"),
    "SO": ("Solothurn", "Soleure", "Soletta", "Solothurn"),
    "BS": ("Basel-Stadt", "Bâle-Ville", "Basilea Città", "Basel-Stadt"),
    "BL": ("Basel-Landschaft", "Bâle-Campagne", "Basilea Campagna", "Basel-Landschaft"),
    "SH": ("Schaffhausen", "Schaffhouse", "Sciaffusa", "Schaffhausen"),
    "AR": (
        "Appenzell Ausserrhoden",
        "Appenzell Rhodes-Extérieures",
        "Appenzello Esterno",
        "Appenzell Ausserrhoden",
    ),
    "AI": (
        "Appenzell Innerrhoden",
        "Appenzell Rhodes-Intérieures",
        "Appenzello Interno",
        "Appenzell Innerrhoden",
    ),
    "SG": ("St. Gallen", "Saint-Gall", "San Gallo", "St. Gallen"),
    "GR": ("Graubünden", "Grisons", "Grigioni", "Graubünden"),
    "AG": ("Aargau", "Argovie", "Argovia", "Aargau"),
    "TG": ("Thurgau", "Thurgovie", "Turgovia", "Thurgau"),
    "TI": ("Tessin", "Tessin", "Ticino", "Ticino"),
    "VD": ("Waadt", "Vaud", "Vaud", "Vaud"),
    "VS": ("Wallis", "Valais", "Vallese", "Valais"),
    "NE": ("Neuenburg", "Neuchâtel", "Neuchâtel", "Neuchâtel"),
    "GE": ("Genf", "Genève", "Ginevra", "Geneva"),
    "JU": ("Jura", "Jura", "Giura", "Jura"),
}

SOURCES = {
    "communes": {
        "file": "bfs_snapshot.csv",
        "institution": "Federal Statistical Office (BFS/OFS)",
        "title": "Official commune register of Switzerland (Amtliches Gemeindeverzeichnis)",
        "dataset_id": "historisiertes-gemeindeverzeichnis-der-schweiz",
        "url": "https://www.agvchapp.bfs.admin.ch/api/communes/snapshot?date={date}",
        "licence": "opendata.swiss terms_open: free use, including commercial use "
        "(https://opendata.swiss/terms-of-use#terms_open)",
    },
    "mutations": {
        "file": "bfs_mutations.csv",
        "institution": "Federal Statistical Office (BFS/OFS)",
        "title": "Official commune register: mutations since 1960",
        "dataset_id": "historisiertes-gemeindeverzeichnis-der-schweiz",
        "url": "https://www.agvchapp.bfs.admin.ch/api/communes/mutations?startPeriod="
        "01-01-1960&endPeriod={date}&includeTerritoryExchange=false",
        "licence": "opendata.swiss terms_open: free use, including commercial use "
        "(https://opendata.swiss/terms-of-use#terms_open)",
    },
    "localities": {
        "file": "ortschaftenverzeichnis_plz_2056.csv.zip",
        "institution": "Federal Office of Topography (swisstopo)",
        "title": "Official directory of towns and cities with postal codes "
        "(Amtliches Ortschaftenverzeichnis mit Postleitzahl)",
        "dataset_id": "amtliches-ortschaftenverzeichnis-mit-postleitzahl-und-perimeter",
        "url": "https://data.geo.admin.ch/ch.swisstopo-vd.ortschaftenverzeichnis_plz/"
        "ortschaftenverzeichnis_plz/ortschaftenverzeichnis_plz_2056.csv.zip",
        "licence": "opendata.swiss terms_open: free use, including commercial use; "
        "source: swisstopo (https://opendata.swiss/terms-of-use#terms_open)",
    },
}


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8")


def _iso(day: str) -> str:
    return dt.datetime.strptime(day, "%d.%m.%Y").date().isoformat() if day else ""


def build(src: Path, retrieved: dt.date) -> dict[str, int]:
    OUT.mkdir(parents=True, exist_ok=True)
    snap = list(csv.DictReader((src / "bfs_snapshot.csv").open(encoding="utf-8-sig")))
    live = [r for r in snap if not r["ValidTo"]]
    # Historical codes are unique within a level only: Vionnaz (commune) and the district
    # of Horgen share one. A commune's parent is a district, or its canton where the canton
    # has no districts.
    districts = {r["HistoricalCode"]: r for r in live if r["Level"] == "2"}
    cantons = sorted((r for r in live if r["Level"] == "1"), key=lambda r: int(r["BfsCode"]))
    canton_of_hist = {r["HistoricalCode"]: r["ShortName"] for r in cantons}
    if sorted(c["ShortName"] for c in cantons) != sorted(CANTON_NAMES):
        raise SystemExit("canton codes in the register differ from CANTON_NAMES")

    def canton_and_district(row: dict[str, str]) -> tuple[str, dict[str, str] | None]:
        district = districts.get(row["Parent"])
        if district is None:
            return canton_of_hist[row["Parent"]], None
        return canton_of_hist[district["Parent"]], district

    communes = []
    for r in sorted((r for r in live if r["Level"] == "3"), key=lambda r: int(r["BfsCode"])):
        canton, district = canton_and_district(r)
        communes.append(
            [
                r["BfsCode"],
                r["Name"],
                canton,
                district["BfsCode"] if district else "",
                district["Name"] if district else "",
                r["HistoricalCode"],
            ]
        )
    _write_csv(
        OUT / "communes.csv",
        ["bfs", "name", "canton", "district_bfs", "district", "historical_code"],
        communes,
    )

    cantons_json = [
        {
            "code": r["ShortName"],
            "bfs": int(r["BfsCode"]),
            "bfs_name": r["Name"],
            "names": dict(zip(("de", "fr", "it", "en"), CANTON_NAMES[r["ShortName"]], strict=True)),
        }
        for r in cantons
    ]
    (OUT / "cantons.json").write_text(
        json.dumps(cantons_json, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )

    with zipfile.ZipFile(src / SOURCES["localities"]["file"]) as z:
        name = next(n for n in sorted(z.namelist()) if n.endswith(".csv"))
        text = z.read(name).decode("utf-8-sig")
    plz = list(csv.DictReader(io.StringIO(text), delimiter=";"))
    localities = sorted(
        (
            [
                r["PLZ4"],
                r["Zusatzziffer"],
                r["Ortschaftsname"],
                r["BFS-Nr"],
                r["Gemeindename"],
                r["Kantonskürzel"],  # empty for Liechtenstein
                r["Sprache"],
                r["Adressenanteil"].removesuffix("%").strip(),
            ]
            for r in plz
        ),
        key=lambda x: (int(x[0]), x[1], x[2], int(x[3])),
    )
    _write_csv(
        OUT / "localities.csv",
        ["npa", "suffix", "name", "commune_bfs", "commune", "canton", "language", "share_pct"],
        localities,
    )

    muts = list(csv.DictReader((src / "bfs_mutations.csv").open(encoding="utf-8-sig")))
    mutations = [
        [
            m["MutationNumber"],
            _iso(m["MutationDate"]),
            m["InitialHistoricalCode"],
            m["InitialCode"],
            m["InitialName"],
            m["TerminalHistoricalCode"],
            m["TerminalCode"],
            m["TerminalName"],
        ]
        for m in muts
        # a new historical code (merger, renaming, change of district); not territory swaps
        if m["InitialHistoricalCode"] != m["TerminalHistoricalCode"]
    ]
    _write_csv(
        OUT / "mutations.csv",
        [
            "mutation",
            "date",
            "from_historical_code",
            "from_bfs",
            "from_name",
            "to_historical_code",
            "to_bfs",
            "to_name",
        ],
        mutations,
    )

    counts = {
        "cantons": len(cantons_json),
        "communes": len(communes),
        "localities": len(localities),
        "mutations": len(mutations),
    }
    manifest = {
        "retrieved": retrieved.isoformat(),
        "state": f"communes as on {retrieved.isoformat()}",
        "counts": counts,
        "sources": {
            key: {
                **{k: v for k, v in s.items() if k != "file"},
                "url": s["url"].format(date=retrieved.strftime("%d-%m-%Y")),
                "file": s["file"],
                "sha256": hashlib.sha256((src / s["file"]).read_bytes()).hexdigest(),
            }
            for key, s in SOURCES.items()
        },
        "canton_names": "Curated table in scripts/territory_build.py (de, fr, it, en).",
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return counts


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(build(Path(sys.argv[1]), dt.date.fromisoformat(sys.argv[2])))
