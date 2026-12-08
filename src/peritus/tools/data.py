"""Deterministic CSV profiling.

`csv_profile` reads a CSV file (or CSV text), detects the delimiter and the type of each
column, and computes per-column statistics, missing values and simple quality warnings.
Swiss conventions are understood: `;` delimiters, decimal commas, apostrophes as
thousands separators (1'234.50) and `...` or `-` for missing values (as in BFS tables).

Files are read only inside the data directory (`PERITUS_DATA_DIR`, default: the working
directory), only with a .csv, .tsv, .txt, .xlsx or .xlsm suffix, and only up to a size
limit. An Excel sheet is read in a worker process (`peritus.readers`) and becomes CSV text.
"""

from __future__ import annotations

import csv
import io
import math
import os
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from peritus.errors import ToolError
from peritus.tools.registry import ToolRegistry

MAX_BYTES = 20 * 1024 * 1024
MAX_TEXT = 5 * 1024 * 1024
SUFFIXES = {".csv", ".tsv", ".txt", ".xlsx", ".xlsm"}
EXCEL = {".xlsx", ".xlsm"}
MAX_COLUMNS = 500
DELIMITERS = [",", ";", "\t", "|"]
MISSING = {"", "na", "n/a", "nan", "null", "none", "-", "--", "...", "…", "x", "()"}
TOP_VALUES = 5
CORRELATION_LIMIT = 10  # numeric columns in the correlation matrix

_NUMBER = re.compile(r"^[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?$")
_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y-%m", "%Y/%m/%d")


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str | None = Field(
        default=None, description="CSV or Excel file, relative to the data directory."
    )
    text: Annotated[str, Field(max_length=MAX_TEXT)] | None = Field(
        default=None, description="CSV content, when no file is given."
    )
    delimiter: Literal[",", ";", "\t", "|"] | None = None
    max_rows: Annotated[int, Field(ge=1, le=1_000_000)] = 200_000

    @model_validator(mode="after")
    def _one_source(self) -> ProfileInput:
        if (self.path is None) == (self.text is None):
            raise ValueError("give either path or text")
        return self


class ColumnProfile(BaseModel):
    name: str
    type: Literal["number", "date", "text", "empty"]
    count: int = Field(description="Non-missing values.")
    missing: int
    distinct: int
    stats: dict[str, float | None] = Field(default_factory=dict)
    first: str | None = None
    last: str | None = None
    top_values: list[tuple[str, int]] = Field(default_factory=list)
    unparsed: int = Field(default=0, description="Values that did not match the column type.")
    decimal: Literal[".", ","] | None = Field(default=None, description="Decimal mark of numbers.")


class CsvProfile(BaseModel):
    source: str
    delimiter: str
    rows: int
    truncated: bool
    columns: list[ColumnProfile]
    correlations: dict[str, dict[str, float | None]] = Field(default_factory=dict)
    warnings: list[str]


# --------------------------------------------------------------------------- reading


def data_dir() -> Path:
    return Path(os.environ.get("PERITUS_DATA_DIR") or Path.cwd()).resolve()


def _read_file(relative: str, sheet: str | None = None, max_rows: int = 1_000_000) -> str:
    """The file as text; an Excel sheet (the first with data, or `sheet`) as CSV."""
    base = data_dir()
    path = (base / relative).resolve()
    if not path.is_relative_to(base):
        raise ToolError(f"'{relative}' is outside the data directory ({base})")
    if path.suffix.lower() not in SUFFIXES:
        raise ToolError(f"Only {', '.join(sorted(SUFFIXES))} files can be read")
    if not path.is_file():
        raise ToolError(f"File not found: '{relative}' in {base}")
    if path.stat().st_size > MAX_BYTES:
        raise ToolError(f"File is larger than {MAX_BYTES // (1024 * 1024)} MB")
    raw = path.read_bytes()
    if path.suffix.lower() in EXCEL:
        from peritus import readers  # imported here: readers needs the sandbox

        read = readers.read_xlsx(raw, sheet=sheet, max_rows=max_rows, max_columns=MAX_COLUMNS)
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(read["header"])
        writer.writerows(read["rows"])
        return out.getvalue()
    if sheet is not None:
        raise ToolError("A sheet can only be chosen in an Excel file")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ToolError("Cannot decode the file (tried UTF-8 and Windows-1252)")


def _sniff_delimiter(sample: str) -> str:
    lines = [line for line in sample.splitlines()[:20] if line.strip()]
    best, best_score = ",", -1
    for d in DELIMITERS:
        counts = [len(next(csv.reader([line], delimiter=d))) for line in lines]
        if not counts or counts[0] < 2:
            continue
        score = sum(c == counts[0] for c in counts) * counts[0]
        if score > best_score:
            best, best_score = d, score
    return best


# --------------------------------------------------------------------------- parsing


def _clean_number(value: str) -> str:
    return value.strip().replace("'", "").replace("’", "").replace(" ", "").replace(" ", "")


def _decimal_style(values: list[str], delimiter: str) -> Literal[".", ","]:
    """Decimal comma only when values look like 1,5 and the delimiter is not a comma."""
    if delimiter == ",":
        return "."
    commas = sum(bool(re.fullmatch(r"[+-]?\d+,\d+", _clean_number(v))) for v in values)
    dots = sum(bool(re.fullmatch(r"[+-]?\d+\.\d+", _clean_number(v))) for v in values)
    return "," if commas > dots else "."


def _to_number(value: str, decimal: str) -> float | None:
    v = _clean_number(value)
    if not _NUMBER.match(v):
        return None
    v = v.replace(".", "").replace(",", ".") if decimal == "," else v.replace(",", "")
    try:
        x = float(v)
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def _to_date(value: str) -> date | None:
    v = value.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    return None


def _r(x: float) -> float | None:
    return round(float(x), 10) if math.isfinite(x) else None


def _profile_column(
    name: str, raw: list[str], delimiter: str
) -> tuple[ColumnProfile, list[float | None]]:
    present = [v.strip() for v in raw if v.strip().lower() not in MISSING]
    decimal = _decimal_style(present, delimiter)
    missing = len(raw) - len(present)
    distinct = len(set(present))
    if not present:
        return ColumnProfile(name=name, type="empty", count=0, missing=missing, distinct=0), []

    numbers = [_to_number(v, decimal) for v in present]
    parsed = [x for x in numbers if x is not None]
    if len(parsed) >= 0.95 * len(present):
        arr = np.asarray(parsed, dtype=float)
        q1, median, q3 = np.percentile(arr, [25, 50, 75])
        profile = ColumnProfile(
            name=name,
            type="number",
            count=len(parsed),
            missing=missing,
            distinct=distinct,
            unparsed=len(present) - len(parsed),
            decimal=decimal,
            stats={
                "mean": _r(arr.mean()),
                "std": _r(arr.std(ddof=1)) if len(arr) > 1 else None,
                "min": _r(arr.min()),
                "q1": _r(q1),
                "median": _r(median),
                "q3": _r(q3),
                "max": _r(arr.max()),
                "sum": _r(float(arr.sum())),
            },
        )
        aligned = [None if v.strip().lower() in MISSING else _to_number(v, decimal) for v in raw]
        return profile, aligned

    dates = [d for d in (_to_date(v) for v in present) if d is not None]
    if len(dates) >= 0.95 * len(present):
        return ColumnProfile(
            name=name,
            type="date",
            count=len(dates),
            missing=missing,
            distinct=distinct,
            unparsed=len(present) - len(dates),
            first=min(dates).isoformat(),
            last=max(dates).isoformat(),
        ), []

    return ColumnProfile(
        name=name,
        type="text",
        count=len(present),
        missing=missing,
        distinct=distinct,
        top_values=Counter(present).most_common(TOP_VALUES),
    ), []


def _correlations(numeric: dict[str, list[float | None]]) -> dict[str, dict[str, float | None]]:
    names = list(numeric)[:CORRELATION_LIMIT]
    out: dict[str, dict[str, float | None]] = {}
    for a in names:
        out[a] = {}
        for b in names:
            pairs = [
                (x, y)
                for x, y in zip(numeric[a], numeric[b], strict=True)
                if x is not None and y is not None
            ]
            if len(pairs) < 3:
                out[a][b] = None
                continue
            xs, ys = np.asarray(pairs, dtype=float).T
            if xs.std() == 0 or ys.std() == 0:
                out[a][b] = None
                continue
            out[a][b] = _r(np.corrcoef(xs, ys)[0, 1])
    return out


def csv_profile(params: ProfileInput) -> CsvProfile:
    """Profile a CSV file: column types, statistics, missing values, quality warnings."""
    text = _read_file(params.path) if params.path is not None else params.text or ""
    if not text.strip():
        raise ToolError("The CSV is empty")
    delimiter = params.delimiter or _sniff_delimiter(text[:20_000])
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = next(reader)
    except StopIteration:
        raise ToolError("The CSV is empty") from None

    warnings: list[str] = []
    names = [h.strip() or f"column_{i + 1}" for i, h in enumerate(header)]
    if len(set(names)) != len(names):
        warnings.append("Duplicate column names.")
    rows: list[list[str]] = []
    ragged = 0
    truncated = False
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        if len(rows) >= params.max_rows:
            truncated = True
            break
        if len(row) != len(names):
            ragged += 1
            row = (row + [""] * len(names))[: len(names)]
        rows.append(row)
    if not rows:
        raise ToolError("The CSV has a header but no data rows")
    if ragged:
        warnings.append(f"{ragged} rows do not have {len(names)} fields (padded or cut).")
    if truncated:
        warnings.append(f"Only the first {params.max_rows} rows were analysed.")
    duplicates = len(rows) - len({tuple(r) for r in rows})
    if duplicates:
        warnings.append(f"{duplicates} duplicate rows.")

    columns: list[ColumnProfile] = []
    numeric: dict[str, list[float | None]] = {}
    for i, name in enumerate(names):
        profile, aligned = _profile_column(name, [r[i] for r in rows], delimiter)
        columns.append(profile)
        if profile.type == "number":
            numeric[name] = aligned

        if profile.unparsed:
            warnings.append(
                f"Column '{name}': {profile.unparsed} values do not match its type ({profile.type})."
            )
        if profile.type != "empty" and profile.missing > 0.2 * len(rows):
            warnings.append(f"Column '{name}': {profile.missing} of {len(rows)} values missing.")

    return CsvProfile(
        source=params.path or "<text>",
        delimiter=delimiter,
        rows=len(rows),
        truncated=truncated,
        columns=columns,
        correlations=_correlations(numeric) if len(numeric) >= 2 else {},
        warnings=warnings,
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "data.csv_profile",
        description="Profile a CSV file: delimiter, column types, statistics, missing values, "
        "pairwise correlations of numeric columns and quality warnings.",
        filesystem=True,
    )(csv_profile)
