"""Convert Fedlex Akoma Ntoso XML files of the CC, CO and CP into the compact snapshots read
by `peritus.law` (one gzip JSON per code and language under src/peritus/data/law/).

Usage:
    python scripts/fedlex_extract.py <folder with the XML files and manifest.json>

The folder holds the files downloaded from the Fedlex filestore and a `manifest.json` listing,
for each file: file, sr, title, eli, language, consolidation_date, download_url, sha256,
retrieved_utc. The script checks each file's SHA-256 against the manifest, keeps the main
articles (not the transitional and final provisions, whose numbers repeat), drops footnotes,
and writes the text word for word, paragraph by paragraph. It is deterministic: the same
input gives the same output bytes.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

AKN = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"
FEDLEX_NS = "{http://fedlex.admin.ch/}"
OUT = Path(__file__).resolve().parents[1] / "src" / "peritus" / "data" / "law"
CODES = {"210": "CC", "220": "CO", "311.0": "CP"}
SUFFIXES = ["bis", "ter", "quater", "quinquies", "sexies", "septies", "octies", "novies", "decies"]
BLOCKS = {f"{AKN}{t}" for t in ("p", "item", "listIntroduction", "num", "blockList")}
REPEALED = re.compile(r"^(Abrogée?s?|Aufgehoben|Abrogat[oaie])\.?$", re.IGNORECASE)


def text_of(el: ET.Element) -> str:
    """Text of an element without footnotes (authorialNote), whitespace collapsed."""
    parts: list[str] = []

    def walk(e: ET.Element) -> None:
        if e.tag == f"{AKN}authorialNote":
            if e.tail:
                parts.append(e.tail)
            return
        if e.tag in BLOCKS:
            parts.append(" ")  # list items and lines are separate words
        if e.text:
            parts.append(e.text)
        for child in e:
            walk(child)
        if e.tail:
            parts.append(e.tail)

    walk(el)
    if el.tail:
        parts.pop()  # the element's own tail is outside it
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def numbers_of(eid: str) -> list[str]:
    """'art_335_c' -> ['335c']; 'art_135_149' -> ['135', ..., '149'];
    'art_226_a_226_d' -> ['226a', '226b', '226c', '226d']; 'art_268_a_bis' -> ['268abis']."""
    tokens = eid.rsplit("/", 1)[-1].split("_")[1:]
    ends: list[list[str]] = []
    for t in tokens:
        if t.isdigit():
            ends.append([t])
        else:
            ends[-1].append(t)
    first, *rest = ["".join(e) for e in ends]
    if not rest:
        return [first]
    last = rest[-1]
    a, b = ends[0], ends[-1]
    if len(a) == 1 and len(b) == 1:
        return [str(n) for n in range(int(a[0]), int(b[0]) + 1)]
    if a[0] == b[0] and len(a) == 2 and len(b) == 2:
        x, y = a[1], b[1]
        if len(x) == 1 and len(y) == 1:
            return [f"{a[0]}{chr(c)}" for c in range(ord(x), ord(y) + 1)]
        if x in SUFFIXES and y in SUFFIXES:
            return [f"{a[0]}{s}" for s in SUFFIXES[SUFFIXES.index(x) : SUFFIXES.index(y) + 1]]
    if a[0] == b[0] and len(a) == 1 and len(b) == 2 and len(b[1]) == 1:  # 274 to 274g
        return [a[0]] + [f"{a[0]}{chr(c)}" for c in range(ord("a"), ord(b[1]) + 1)]
    return [first, last]


def articles(root: ET.Element) -> list[dict]:
    body = root.find(f"{AKN}act/{AKN}body")
    found: list[dict] = []

    def walk(e: ET.Element, path: list[str]) -> None:
        for child in e:
            if child.tag == f"{AKN}article":
                found.append(article(child, path))
                continue
            sub = path
            if child.get(f"{FEDLEX_NS}role") == "marginal":
                heading = child.find(f"{AKN}heading")
                num = child.find(f"{AKN}num")
                label = " ".join(
                    x for x in (text_of(num) if num is not None else "",
                                text_of(heading) if heading is not None else "") if x
                )  # fmt: skip
                if label:
                    sub = [*path, label]
            walk(child, sub)

    walk(body, [])
    return found


def article(el: ET.Element, path: list[str]) -> dict:
    eid = el.get("eId", "")
    own = el.find(f"{AKN}heading")
    paragraphs = []
    for p in el.findall(f"{AKN}paragraph"):
        num = p.find(f"{AKN}num")
        body = "".join(text_of(c) + " " for c in p if c.tag != f"{AKN}num").strip()
        paragraphs.append({"num": text_of(num) if num is not None else "", "text": body})
    if paragraphs:
        text = "\n".join(f"{p['num']} {p['text']}".strip() for p in paragraphs)
    else:
        text = " ".join(
            text_of(c) for c in el if c.tag not in (f"{AKN}num", f"{AKN}heading")
        ).strip()
    title = text_of(own) if own is not None else (path[-1] if path else None)
    if title:
        title = re.sub(r"^([A-Z]{1,4}|[IVXLC]+(bis|ter)?|[a-z]{1,2}|\d+)\.\s+", "", title)
    return {
        "eid": eid,
        "numbers": numbers_of(eid),
        "title": title,
        "path": path,
        "text": text,
        "paragraphs": paragraphs,
        "repealed": not text or bool(REPEALED.match(text)),
    }


def convert(folder: Path) -> list[Path]:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    written = []
    for entry in manifest:
        raw = (folder / entry["file"]).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != entry["sha256"]:
            raise SystemExit(f"{entry['file']}: SHA-256 {digest} differs from the manifest")
        root = ET.fromstring(raw)
        items = []
        for a in articles(root):
            if "/" in a["eid"]:
                continue  # transitional and final provisions: numbers repeat
            for n in a.pop("numbers"):
                items.append({"number": n, **a})
        seen = [i["number"] for i in items]
        dupes = {n for n in seen if seen.count(n) > 1}
        if dupes:
            raise SystemExit(f"{entry['file']}: article numbers repeat: {sorted(dupes)[:10]}")
        eli_path = entry["eli"].split("/eli/", 1)[1]
        snapshot = {
            "code": CODES[entry["sr"]],
            "sr": entry["sr"],
            "language": entry["language"],
            "title": entry["title"],
            "eli": entry["eli"],
            "consolidation": entry["consolidation_date"],
            "url": f"https://www.fedlex.admin.ch/eli/{eli_path}/{entry['language']}",
            "download_url": entry["download_url"],
            "sha256": entry["sha256"],
            "retrieved_at": entry["retrieved_utc"].replace("Z", "+00:00"),
            "licence": "Official text, not protected by copyright (art. 5 URG/LDA)",
            "articles": items,
        }
        out = OUT / f"{entry['sr'].replace('.', '_')}_{entry['language']}.json.gz"
        data = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode()
        out.write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
        written.append(out)
        print(f"{out.name}: {len(items)} article numbers from {entry['file']}")
    return written


if __name__ == "__main__":
    convert(Path(sys.argv[1]))
