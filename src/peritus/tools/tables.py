"""Questions about a table (CSV or Excel): profile, totals, duplicates, comparison.

The model never writes a query. It names an operation and columns (`group_by: ["Client"]`,
`value_column: "Montant"`, a filter `{column: "Statut", op: "equals", value: "payé"}`);
Python matches those names against the header, reads each column with the Swiss rules of
`tools.data` (1'234.50, decimal commas, 31.12.2026) and builds the SQL itself. In that SQL
columns are only ever called c0, c1… and every value is a bound parameter, so neither a
column name nor a cell can change the query.

DuckDB runs in a worker process (`peritus.sandbox`) with a time limit and a memory cap, no
file system or network access (`enable_external_access = false`) and a locked
configuration. Amounts are summed as DECIMAL(38, 10), never as floats.
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

from peritus.errors import ToolError
from peritus.sandbox import Worker
from peritus.tools import data
from peritus.tools.registry import ToolRegistry
from peritus.verify import EXACT, HALF_CENTIME, Tolerance, Verification, check, verification

TIME_LIMIT_S = 30.0
MEMORY_LIMIT = 2 << 30  # bytes, POSIX only (DuckDB itself is held to DUCKDB_MEMORY)
DUCKDB_MEMORY = "512MB"
MAX_ROWS = 1_000_000
MAX_GROUPS = 500
MAX_LISTED = 100  # duplicates, keys only in one file, changed cells
MAX_LINES = 20  # line numbers listed per duplicate group

Column = Annotated[str, Field(min_length=1, max_length=200)]
Text = Annotated[str, Field(max_length=data.MAX_TEXT)]


# --------------------------------------------------------------------------- inputs


class _Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str | None = Field(
        default=None, description="CSV or Excel file, relative to the data directory."
    )
    text: Text | None = Field(default=None, description="CSV content, when no file is given.")
    sheet: Annotated[str, Field(max_length=100)] | None = Field(
        default=None, description="Excel sheet (default: the first with data)."
    )
    delimiter: Literal[",", ";", "\t", "|"] | None = None

    @model_validator(mode="after")
    def _one_source(self) -> _Source:
        if self.path is not None and self.text is not None:
            # A file sent with the request reaches `text` (skill.yaml `documents`); a path
            # next to it is the file's name, which a model copied, not a file to open.
            self.path = None
        if self.path is None and self.text is None:
            raise ValueError("give either path or text")
        return self


class ProfileRequest(_Source):
    operation: Literal["profile"]
    max_rows: Annotated[int, Field(ge=1, le=MAX_ROWS)] = 200_000


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    column: Column
    op: Literal["equals", "not_equals", "contains", "greater", "less", "from", "until"] = Field(
        description="equals/not_equals/contains compare text (case ignored); greater/less "
        "compare numbers; from/until compare dates or numbers, bounds included."
    )
    value: Annotated[str, Field(min_length=1, max_length=200)]


class TotalsRequest(_Source):
    operation: Literal["totals"]
    value_column: Column | None = Field(
        default=None, description="Column to add up; none counts the rows."
    )
    aggregate: Literal["sum", "count", "mean", "min", "max"] = "sum"
    group_by: list[Column] = Field(
        default_factory=list, max_length=3, description="Columns that form the groups."
    )
    date_column: Column | None = Field(
        default=None, description="Date column for `period` (found by name when omitted)."
    )
    period: Literal["month", "quarter", "year"] | None = Field(
        default=None, description="Also group by month, quarter or year of the date column."
    )
    filters: list[Filter] = Field(default_factory=list, max_length=5)
    top: Annotated[int, Field(ge=1, le=MAX_GROUPS)] | None = Field(
        default=None, description="Keep only the largest groups."
    )


class DuplicatesRequest(_Source):
    operation: Literal["duplicates"]
    columns: list[Column] = Field(
        default_factory=list,
        max_length=10,
        description="Columns that must be equal; none compares whole rows.",
    )


class CompareRequest(_Source):
    operation: Literal["compare"]
    other_path: str | None = Field(
        default=None, description="Second CSV or Excel file, relative to the data directory."
    )
    other_text: Text | None = Field(default=None, description="Second CSV content.")
    other_sheet: Annotated[str, Field(max_length=100)] | None = None
    key_columns: list[Column] = Field(
        min_length=1, max_length=5, description="Columns that identify a row in both files."
    )
    columns: list[Column] = Field(
        default_factory=list,
        max_length=50,
        description="Columns to compare; none compares every column of both files.",
    )

    @model_validator(mode="after")
    def _two_sources(self) -> CompareRequest:
        if (self.other_path is None) == (self.other_text is None):
            raise ValueError("give either other_path or other_text")
        return self


TableRequest = Annotated[
    ProfileRequest | TotalsRequest | DuplicatesRequest | CompareRequest,
    Field(discriminator="operation"),
]


class AnalyzeInput(RootModel[TableRequest]):
    """One question about a table, selected by `operation`."""


# --------------------------------------------------------------------------- outputs


class Group(BaseModel):
    label: str = Field(description="Group values and period, joined by ' · '.")
    keys: dict[str, str | None] = Field(default_factory=dict)
    period: str | None = None
    value: float | None
    count: int = Field(description="Rows in the group.")


class Duplicate(BaseModel):
    label: str
    count: int = Field(description="Rows with these values.")
    lines: list[int] = Field(description="Line numbers in the file (header = line 1).")


class Change(BaseModel):
    key: str
    column: str
    first: str | None
    second: str | None


class Comparison(BaseModel):
    key_columns: list[str]
    compared_columns: list[str]
    rows_first: int
    rows_second: int
    matched: int = Field(description="Keys found in both files.")
    unchanged: int
    changed_rows: int
    changed_cells: int
    only_in_first: int
    only_in_second: int
    only_in_first_keys: list[str]
    only_in_second_keys: list[str]
    changes: list[Change]


class TableResult(BaseModel):
    operation: str
    source: str
    rows: int = Field(description="Data rows read (without the header).")
    method: str = Field(description="What was computed, in words.")
    profile: data.CsvProfile | None = None
    groups: list[Group] = Field(default_factory=list)
    total: float | None = Field(
        default=None, description="The aggregate over all rows kept (sum, mean...)."
    )
    rows_used: int | None = Field(default=None, description="Rows kept by the filters.")
    rows_without_value: int | None = Field(
        default=None, description="Kept rows whose value is missing or not a number."
    )
    duplicates: list[Duplicate] = Field(default_factory=list)
    duplicate_groups: int | None = None
    duplicate_rows: int | None = Field(
        default=None, description="Rows that repeat an earlier row (copies beyond the first)."
    )
    comparison: Comparison | None = None
    warnings: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- reading


class _Table:
    def __init__(self, source: str, header: list[str], rows: list[list[str]], delimiter: str):
        self.source, self.header, self.rows, self.delimiter = source, header, rows, delimiter
        self.warnings: list[str] = []

    def index(self, name: str) -> int:
        """The column called `name`: exact, then ignoring case, spaces and accents."""
        hits = [i for i, h in enumerate(self.header) if h == name]
        if not hits:
            hits = [i for i, h in enumerate(self.header) if _key(h) == _key(name)]
        if len(hits) == 1:
            return hits[0]
        listed = ", ".join(f"'{h}'" for h in self.header[:40])
        if hits:
            raise ToolError(f"Several columns are called '{name}' in {self.source}")
        raise ToolError(f"No column '{name}' in {self.source} (columns: {listed})")

    def column(self, i: int) -> list[str]:
        return [r[i] for r in self.rows]


def _key(text: str) -> str:
    import unicodedata

    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[\s_\-.]+", " ", plain).strip().lower()


def _read(path: str | None, text: str | None, sheet: str | None, delimiter: str | None) -> _Table:
    import csv
    import io

    content = data._read_file(path, sheet, MAX_ROWS) if path is not None else text or ""
    if path is None and sheet is not None:
        raise ToolError("A sheet can only be chosen in an Excel file")
    if not content.strip():
        raise ToolError("The table is empty")
    delim = delimiter or data._sniff_delimiter(content[:20_000])
    reader = csv.reader(io.StringIO(content), delimiter=delim)
    try:
        header = [h.strip() for h in next(reader)]
    except StopIteration:
        raise ToolError("The table is empty") from None
    except csv.Error as exc:
        raise ToolError(f"Cannot read the table: {exc}") from None
    names = [h or f"column_{i + 1}" for i, h in enumerate(header)]
    rows: list[list[str]] = []
    ragged = 0
    try:
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            if len(rows) >= MAX_ROWS:
                raise ToolError(f"The table has more than {MAX_ROWS:,} rows")
            if len(row) != len(names):
                ragged += 1
                row = (row + [""] * len(names))[: len(names)]
            rows.append([c.strip() for c in row])
    except csv.Error as exc:
        raise ToolError(f"Cannot read the table: {exc}") from None
    if not rows:
        raise ToolError("The table has a header but no data rows")
    table = _Table(path or "<text>", names, rows, delim)
    if ragged:
        table.warnings.append(f"Rows without {len(names)} fields (padded or cut): {ragged}.")
    return table


ColumnType = Literal["number", "date", "text"]


def _typed(table: _Table, i: int, share: float = 0.95) -> tuple[ColumnType, list[str | None]]:
    """The column's type and its values as DuckDB reads them: '1234.5', '2026-01-31', text.
    Missing values become None. In a number or date column, a value that does not read as
    one becomes None too (a column named by the request needs only `share` of them)."""
    raw = table.column(i)
    present = [v for v in raw if v.lower() not in data.MISSING]
    decimal = data._decimal_style(present, table.delimiter)
    numbers = [_decimal_text(v, decimal) for v in present]
    if present and sum(x is not None for x in numbers) >= share * len(present):
        out: list[str | None] = []
        for v in raw:
            x = None if v.lower() in data.MISSING else _decimal_text(v, decimal)
            out.append(x)
        return "number", out
    dates = [data._to_date(v) for v in present]
    if present and sum(d is not None for d in dates) >= share * len(present):
        return "date", [
            (d.isoformat() if (d := data._to_date(v)) else None)
            if v.lower() not in data.MISSING
            else None
            for v in raw
        ]
    return "text", [None if v.lower() in data.MISSING else v for v in raw]


_POINT = re.compile(r"^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$")  # 1,080.50 or 1080.50
_COMMA = re.compile(r"^[+-]?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$")  # 1.080,50 or 1080,50


def _decimal_text(value: str, decimal: str) -> str | None:
    """'1'234,50' -> '1234.50', exactly as written (no float on the way). A value written
    in the other convention ('300,00' among 1'250.50) is not a number: never 30000."""
    v = data._clean_number(value)
    if v.endswith("-") and v[:-1].replace(".", "").replace(",", "").isdigit():
        v = "-" + v[:-1]  # 120.00- (bank exports)
    if not (_COMMA if decimal == "," else _POINT).match(v):
        return None
    v = v.replace(".", "").replace(",", ".") if decimal == "," else v.replace(",", "")
    try:
        d = Decimal(v)
    except ArithmeticError:
        return None
    return format(d, "f") if d.is_finite() else None


def _number(value: str) -> str:
    """A filter value typed by the model or the person ('1'000', '12,5') as a decimal."""
    for decimal in (".", ","):
        x = _decimal_text(value, decimal)
        if x is not None:
            return x
    raise ToolError(f"'{value}' is not a number")


def _date(value: str) -> str:
    d = data._to_date(value)
    if d is None:
        raise ToolError(f"'{value}' is not a date (use 2026-03-31 or 31.03.2026)")
    return d.isoformat()


# --------------------------------------------------------------------------- worker


def _run_query(payload: dict[str, Any]) -> list[tuple[Any, ...]]:
    """Worker side: load the columns as tables and run one statement built by Python."""
    import duckdb
    import numpy as np

    con = duckdb.connect(
        ":memory:",
        config={
            "enable_external_access": False,
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "threads": 2,
            "memory_limit": DUCKDB_MEMORY,
        },
    )
    try:
        con.execute("SET lock_configuration = true")
        for name, columns in payload["tables"].items():
            frame = {c: np.array(values, dtype=object) for c, values in columns.items()}
            con.register(name, frame)
        rows = con.execute(payload["sql"], payload["params"]).fetchall()
    finally:
        con.close()
    return [tuple(_plain(v) for v in row) for row in rows]


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


OPERATIONS = {"query": _run_query}

WORKER = Worker(
    "peritus.tools.tables",
    time_limit=TIME_LIMIT_S,
    memory_limit=MEMORY_LIMIT,
    warm=("duckdb",),
    what="table query",
)


def _query(
    sql: str, params: list[Any], tables: dict[str, dict[str, list[Any]]]
) -> list[tuple[Any, ...]]:
    import importlib.util

    if importlib.util.find_spec("duckdb") is None:
        raise ToolError("Table questions need the 'tables' extra (uv sync --extra tables)")
    rows: list[tuple[Any, ...]] = WORKER.run(
        "query", {"sql": sql, "params": params, "tables": tables}
    )
    return rows


def _float(text: Any) -> float | None:
    if text is None:
        return None
    x = float(Decimal(str(text)))
    return round(x, 10)


# --------------------------------------------------------------------------- totals

_PERIOD_SQL = {
    "month": "strftime(d, '%Y-%m')",
    "quarter": "CAST(year(d) AS VARCHAR) || '-Q' || CAST(quarter(d) AS VARCHAR)",
    "year": "CAST(year(d) AS VARCHAR)",
}
_AGGREGATE_SQL = {
    "sum": "sum(v)",
    "mean": "avg(v)",
    "min": "min(v)",
    "max": "max(v)",
}
_DATE_NAMES = {"date", "datum", "data", "date de valeur", "valuta", "buchungsdatum",
               "date comptable", "booking date", "value date", "data valuta"}  # fmt: skip


def _filters(
    table: _Table, filters: list[Filter], columns: dict[str, list[Any]]
) -> tuple[list[str], list[Any], list[str]]:
    """WHERE clauses with bound values, and the filters in words."""
    clauses: list[str] = []
    params: list[Any] = []
    words: list[str] = []
    for n, f in enumerate(filters):
        i = table.index(f.column)
        kind, values = _typed(table, i, share=0.5)
        name = f"f{n}"
        header = table.header[i]
        if f.op in ("equals", "not_equals", "contains"):
            columns[name] = [None if v.lower() in data.MISSING else v for v in table.column(i)]
            if f.op == "contains":
                clauses.append(f"contains(lower({name}), lower(?))")
            else:
                same = f"lower(trim({name})) = lower(trim(?))"
                clauses.append(same if f.op == "equals" else f"({name} IS NULL OR NOT {same})")
            params.append(f.value)
            verb = {"equals": "equals", "not_equals": "does not equal", "contains": "contains"}
            words.append(f"where '{header}' {verb[f.op]} '{f.value}'")
            continue
        if kind == "number":
            cast, bound = f"TRY_CAST({name} AS DECIMAL(38, 10))", _number(f.value)
        elif kind == "date":
            cast, bound = f"TRY_CAST({name} AS DATE)", _date(f.value)
        else:
            raise ToolError(f"Column '{header}' holds text: use equals or contains")
        columns[name] = values
        sign = {"greater": ">", "less": "<", "from": ">=", "until": "<="}[f.op]
        clauses.append(
            f"{cast} {sign} CAST(? AS {'DATE' if kind == 'date' else 'DECIMAL(38, 10)'})"
        )
        params.append(bound)
        words.append(f"where '{header}' {sign} {bound}")
    return clauses, params, words


def _date_column(table: _Table, given: str | None) -> int:
    if given is not None:
        return table.index(given)
    named = [i for i, h in enumerate(table.header) if _key(h) in _DATE_NAMES]
    if len(named) == 1:
        return named[0]
    typed = [i for i in range(len(table.header)) if _typed(table, i)[0] == "date"]
    if len(typed) == 1:
        return typed[0]
    raise ToolError("Name the date column for totals by period (several or none found)")


def totals(p: TotalsRequest) -> TableResult:
    table = _read(p.path, p.text, p.sheet, p.delimiter)
    warnings = list(table.warnings)
    if p.aggregate != "count" and p.value_column is None:
        raise ToolError(f"Name the column to {p.aggregate} (value_column)")
    if p.aggregate == "count":
        p = p.model_copy(update={"value_column": None})  # a count counts rows
    columns: dict[str, list[Any]] = {"line": list(range(2, len(table.rows) + 2))}
    select: list[str] = []
    group_names: list[str] = []
    for n, name in enumerate(p.group_by):
        i = table.index(name)
        group_names.append(table.header[i])
        columns[f"g{n}"] = [
            None if v.lower() in data.MISSING else " ".join(v.split()) for v in table.column(i)
        ]
        select.append(f"g{n}")
    value_name = None
    if p.value_column is not None:
        i = table.index(p.value_column)
        value_name = table.header[i]
        kind, values = _typed(table, i, share=0.5)
        if kind != "number":
            raise ToolError(f"Column '{value_name}' does not hold numbers")
        columns["v"] = values
    else:
        columns["v"] = [None] * len(table.rows)
    period_select = None
    date_name = None
    if p.period is not None or p.date_column is not None:
        i = _date_column(table, p.date_column)
        date_name = table.header[i]
        kind, values = _typed(table, i, share=0.5)
        if kind != "date":
            raise ToolError(f"Column '{date_name}' does not hold dates")
        columns["d"] = values
        if p.period is not None:
            period_select = _PERIOD_SQL[p.period]
    if "d" not in columns:
        columns["d"] = [None] * len(table.rows)
    where, params, filter_words = _filters(table, p.filters, columns)
    v = "TRY_CAST(v AS DECIMAL(38, 10))"
    d = "TRY_CAST(d AS DATE)"
    agg = "NULL" if p.aggregate == "count" else _AGGREGATE_SQL[p.aggregate]
    base = (
        f"SELECT {', '.join(select + ['v', 'd']) if select else 'v, d'} FROM ("
        f"SELECT * REPLACE ({v} AS v, {d} AS d) FROM t"
        + (f" WHERE {' AND '.join(where)}" if where else "")
        + ")"
    )
    keys = select + (["p"] if period_select else [])
    key_sql = select + ([f"{period_select} AS p"] if period_select else [])
    order = "p, value DESC" if period_select else "value DESC NULLS LAST"
    if p.top is not None:
        order = "value DESC NULLS LAST"
    if keys:
        sql = (
            f"SELECT {', '.join(key_sql)}, {agg} AS value, count(*) AS n "
            f"FROM ({base}) GROUP BY ALL ORDER BY {order}, {', '.join(keys)} "
            f"LIMIT {(p.top or MAX_GROUPS) + 1}"
        )
        found = _query(sql, params, {"t": columns})
    else:
        found = []
    overall = _query(
        f"SELECT {agg} AS value, count(*) AS n, count(v) AS nv FROM ({base})",
        params,
        {"t": columns},
    )[0]
    rows_used, with_value = int(overall[1]), int(overall[2])
    if not p.top and len(found) > MAX_GROUPS:
        warnings.append(f"Only the first {MAX_GROUPS} groups are listed.")
    groups: list[Group] = []
    for row in found[: p.top or MAX_GROUPS]:
        key_values = dict(zip(group_names, row[: len(select)], strict=True))
        period = row[len(select)] if period_select else None
        label = " · ".join(
            [str(k) if k is not None else "(empty)" for k in key_values.values()]
            + ([period or "(no date)"] if period_select else [])
        )
        groups.append(
            Group(
                label=label,
                keys=key_values,
                period=period,
                value=_float(row[len(keys)]),
                count=int(row[len(keys) + 1]),
            )
        )
    without = rows_used - with_value if value_name is not None else None
    if without:
        warnings.append(f"Rows without a number in '{value_name}', left out: {without}.")
    seen: dict[str, str] = {}
    for g in groups:
        if g.label.lower() in seen and seen[g.label.lower()] != g.label:
            warnings.append(
                f"Groups '{seen[g.label.lower()]}' and '{g.label}' differ only by case."
            )
        seen.setdefault(g.label.lower(), g.label)
    if period_select and any(g.period is None for g in groups):
        warnings.append(f"Some rows have no date in '{date_name}': group '(no date)'.")
    if rows_used == 0:
        warnings.append("No row matches the filters.")
    # Parts joined by "; ", each one a sentence of the phrase catalogue (peritus.phrases).
    what = {"sum": "Sum", "mean": "Mean", "min": "Minimum", "max": "Maximum"}
    parts = [f"{what[p.aggregate]} of '{value_name}'" if value_name else "Number of rows"]
    if group_names:
        parts.append("per " + ", ".join(f"'{g}'" for g in group_names))
    if p.period:
        parts.append(f"per {p.period} of '{date_name}'")
    parts += filter_words
    if p.top:
        parts.append(f"largest {p.top} groups")
    parts.append("computed by DuckDB with exact decimals")
    return TableResult(
        operation="totals",
        source=table.source,
        rows=len(table.rows),
        method="; ".join(parts),
        groups=groups,
        total=_float(overall[0]),
        rows_used=rows_used,
        rows_without_value=without,
        warnings=warnings,
    )


# --------------------------------------------------------------------------- duplicates


def _normalised(table: _Table, i: int, kind: ColumnType | None = None) -> list[str | None]:
    """Values compared for equality: numbers as decimals (1'250.50 = 1250.5), dates in ISO
    form, text without case or repeated spaces. A value that does not read as the column's
    type is compared as text, so two different unreadable values never match."""
    if kind is None:
        kind = _typed(table, i, share=0.5)[0]
    raw = table.column(i)
    decimal = data._decimal_style(raw, table.delimiter)
    out: list[str | None] = []
    for v in raw:
        if v.lower() in data.MISSING:
            out.append(None)
            continue
        if kind == "number" and (x := _decimal_text(v, decimal)) is not None:
            out.append(format(Decimal(x).normalize(), "f"))
        elif kind == "date" and (d := data._to_date(v)) is not None:
            out.append(d.isoformat())
        else:
            out.append(" ".join(v.split()).lower())
    return out


def _shared_kind(first: _Table, a: int, second: _Table, b: int) -> ColumnType:
    """One type for a column of two files: number or date only if both read as such."""
    ka, kb = _typed(first, a, share=0.5)[0], _typed(second, b, share=0.5)[0]
    return ka if ka == kb else "text"


def duplicates(p: DuplicatesRequest) -> TableResult:
    table = _read(p.path, p.text, p.sheet, p.delimiter)
    indexes = [table.index(c) for c in p.columns] or list(range(len(table.header)))
    names = [table.header[i] for i in indexes]
    columns: dict[str, list[Any]] = {"line": list(range(2, len(table.rows) + 2))}
    for n, i in enumerate(indexes):
        columns[f"k{n}"] = _normalised(table, i)
    keys = ", ".join(f"k{n}" for n in range(len(indexes)))
    sql = (
        f"SELECT min(line) AS first, count(*) AS n, list(line ORDER BY line) AS lines "
        f"FROM t GROUP BY {keys} HAVING count(*) > 1 ORDER BY n DESC, first"
    )
    found = _query(sql, [], {"t": columns})
    listed: list[Duplicate] = []
    for first, n, lines in found[:MAX_LISTED]:
        row = table.rows[int(first) - 2]
        label = " · ".join(row[i] or "(empty)" for i in indexes)
        listed.append(Duplicate(label=label[:200], count=int(n), lines=lines[:MAX_LINES]))
    extra = sum(int(n) - 1 for _, n, _ in found)
    warnings = list(table.warnings)
    if len(found) > MAX_LISTED:
        warnings.append(f"Only the first {MAX_LISTED} groups of duplicates are listed.")
    scope = (
        "Rows equal in every column"
        if not p.columns
        else "Rows with the same values in " + ", ".join(f"'{n}'" for n in names)
    )
    return TableResult(
        operation="duplicates",
        source=table.source,
        rows=len(table.rows),
        method=f"{scope}; numbers and dates compared as values, text without case or extra spaces",
        duplicates=listed,
        duplicate_groups=len(found),
        duplicate_rows=extra,
        warnings=warnings,
    )


# --------------------------------------------------------------------------- compare


def compare(p: CompareRequest) -> TableResult:
    first = _read(p.path, p.text, p.sheet, p.delimiter)
    second = _read(p.other_path, p.other_text, p.other_sheet, None)
    second.source = p.other_path or "<second text>"
    key_pairs = [(first.index(k), second.index(k)) for k in p.key_columns]
    key_names = [first.header[a] for a, _ in key_pairs]
    if p.columns:
        pairs = [(first.index(c), second.index(c)) for c in p.columns]
    else:
        keyed = {a for a, _ in key_pairs}
        pairs = []
        for a, name in enumerate(first.header):
            if a in keyed:
                continue
            hits = [b for b, h in enumerate(second.header) if _key(h) == _key(name)]
            if len(hits) == 1:
                pairs.append((a, hits[0]))
    names = [first.header[a] for a, _ in pairs]
    warnings = first.warnings + second.warnings
    missing = [h for h in second.header if _key(h) not in {_key(n) for n in first.header}]
    if not p.columns and missing:
        warnings.append(f"Columns only in the second file: {', '.join(missing[:10])}.")

    key_kinds = [_shared_kind(first, x, second, y) for x, y in key_pairs]
    kinds = [_shared_kind(first, x, second, y) for x, y in pairs]

    def frame(table: _Table, side: int) -> dict[str, list[Any]]:
        out: dict[str, list[Any]] = {"line": list(range(2, len(table.rows) + 2))}
        for n, pair in enumerate(key_pairs):
            out[f"k{n}"] = _normalised(table, pair[side], key_kinds[n])
        for n, pair in enumerate(pairs):
            out[f"c{n}"] = _normalised(table, pair[side], kinds[n])
            out[f"r{n}"] = table.column(pair[side])
        return out

    first_frame, second_frame = frame(first, 0), frame(second, 1)
    k = [f"k{n}" for n in range(len(key_pairs))]
    keys = ", ".join(k)
    on = " AND ".join(f"a.{x} IS NOT DISTINCT FROM b.{x}" for x in k)
    dedup = "QUALIFY row_number() OVER (PARTITION BY {keys} ORDER BY line) = 1"
    ua = f"(SELECT * FROM a {dedup.format(keys=keys)})"
    ub = f"(SELECT * FROM b {dedup.format(keys=keys)})"
    tables = {"a": first_frame, "b": second_frame}
    counts = _query(
        f"SELECT (SELECT count(*) - count(DISTINCT ({keys})) FROM a), "
        f"(SELECT count(*) - count(DISTINCT ({keys})) FROM b)",
        [],
        tables,
    )[0]
    for n, side in zip(counts, (first, second), strict=True):
        if n:
            warnings.append(
                f"Rows that repeat a key in {side.source} (only the first is compared): {n}."
            )
    only_a = _query(
        f"SELECT x.line FROM {ua} x ANTI JOIN {ub} y ON "
        + " AND ".join(f"x.{c} IS NOT DISTINCT FROM y.{c}" for c in k)
        + " ORDER BY x.line",
        [],
        tables,
    )
    only_b = _query(
        f"SELECT y.line FROM {ub} y ANTI JOIN {ua} x ON "
        + " AND ".join(f"x.{c} IS NOT DISTINCT FROM y.{c}" for c in k)
        + " ORDER BY y.line",
        [],
        tables,
    )
    diff_terms = [f"(a.c{n} IS DISTINCT FROM b.c{n})" for n in range(len(pairs))]
    changed_any = " OR ".join(diff_terms) or "false"
    matched_sql = f"FROM {ua} a JOIN {ub} b ON {on}"
    stats = _query(
        f"SELECT count(*), count(*) FILTER (WHERE {changed_any}) {matched_sql}", [], tables
    )[0]
    matched, changed_rows = int(stats[0]), int(stats[1])
    changes: list[Change] = []
    changed_cells = 0
    if pairs:
        union = " UNION ALL ".join(
            f"SELECT a.line AS line, {n} AS col, a.r{n} AS x, b.r{n} AS y {matched_sql} "
            f"WHERE a.c{n} IS DISTINCT FROM b.c{n}"
            for n in range(len(pairs))
        )
        cells = _query(f"SELECT count(*) FROM ({union})", [], tables)[0][0]
        changed_cells = int(cells)
        found = _query(
            f"SELECT line, col, x, y FROM ({union}) ORDER BY line, col LIMIT {MAX_LISTED}",
            [],
            tables,
        )
        for line, col, x, y in found:
            row = first.rows[int(line) - 2]
            changes.append(
                Change(
                    key=_label(row, [p_[0] for p_ in key_pairs]),
                    column=names[int(col)],
                    first=x or None,
                    second=y or None,
                )
            )
    if changed_cells > MAX_LISTED:
        warnings.append(f"Only the first {MAX_LISTED} changed cells are listed.")
    a_keys = [_label(first.rows[int(r[0]) - 2], [x for x, _ in key_pairs]) for r in only_a]
    b_keys = [_label(second.rows[int(r[0]) - 2], [y for _, y in key_pairs]) for r in only_b]
    comparison = Comparison(
        key_columns=key_names,
        compared_columns=names,
        rows_first=len(first.rows),
        rows_second=len(second.rows),
        matched=matched,
        unchanged=matched - changed_rows,
        changed_rows=changed_rows,
        changed_cells=changed_cells,
        only_in_first=len(only_a),
        only_in_second=len(only_b),
        only_in_first_keys=a_keys[:MAX_LISTED],
        only_in_second_keys=b_keys[:MAX_LISTED],
        changes=changes,
    )
    return TableResult(
        operation="compare",
        source=f"{first.source} / {second.source}",
        rows=len(first.rows),
        method=f"Rows matched on {', '.join(repr(n) for n in key_names)}; "
        f"columns compared: {len(names)}; numbers and dates compared as values, text without "
        "case or extra spaces",
        comparison=comparison,
        warnings=warnings,
    )


def _label(row: list[str], indexes: list[int]) -> str:
    return " · ".join(row[i] or "(empty)" for i in indexes)[:200]


# --------------------------------------------------------------------------- verify


class VerifyInput(BaseModel):
    request: TableRequest
    computed: TableResult


def _kept(table: _Table, filters: list[Filter]) -> list[bool]:
    """The filters applied row by row in Python (not by DuckDB)."""
    keep = [True] * len(table.rows)
    for f in filters:
        i = table.index(f.column)
        raw = table.column(i)
        if f.op in ("equals", "not_equals", "contains"):
            want = " ".join(f.value.split()).lower()
            for r, cell in enumerate(raw):
                text = None if cell.lower() in data.MISSING else " ".join(cell.split()).lower()
                ok = (
                    text == want
                    if f.op == "equals"
                    else text != want
                    if f.op == "not_equals"
                    else text is not None and f.value.lower() in cell.lower()
                )
                keep[r] = keep[r] and ok
            continue
        kind, values = _typed(table, i, share=0.5)
        bound: Any = Decimal(_number(f.value)) if kind == "number" else _date(f.value)
        for r, v in enumerate(values):
            if v is None:
                keep[r] = False
                continue
            x: Any = Decimal(v) if kind == "number" else v
            keep[r] = (
                keep[r]
                and {
                    "greater": x > bound,
                    "less": x < bound,
                    "from": x >= bound,
                    "until": x <= bound,
                }[f.op]
            )
    return keep


def _verify_totals(p: TotalsRequest, c: TableResult) -> Verification:
    table = _read(p.path, p.text, p.sheet, p.delimiter)
    keep = _kept(table, p.filters)
    values: list[Decimal] = []
    if p.aggregate != "count" and p.value_column is not None:
        _, typed = _typed(table, table.index(p.value_column), share=0.5)
        values = [Decimal(v) for v, k in zip(typed, keep, strict=True) if k and v is not None]
    used = sum(keep)
    checks = [check("rows_used", used, c.rows_used or 0, EXACT)]
    if p.aggregate == "sum":
        checks.append(check("total", sum(values, Decimal(0)), c.total or 0, HALF_CENTIME))
    elif values and p.aggregate in ("min", "max"):
        expected = min(values) if p.aggregate == "min" else max(values)
        checks.append(check("total", expected, c.total or 0, EXACT))
    elif values and p.aggregate == "mean":
        mean = sum(values, Decimal(0)) / len(values)
        checks.append(check("total", mean, c.total or 0, Tolerance(relative=1e-9)))
    complete = p.top is None and len(c.groups) < MAX_GROUPS and bool(p.group_by or p.period)
    if complete:
        checks.append(check("group_rows", used, sum(g.count for g in c.groups), EXACT))
        if p.aggregate == "sum":
            listed = sum(
                (Decimal(str(g.value)) for g in c.groups if g.value is not None), Decimal(0)
            )
            checks.append(check("group_total", sum(values, Decimal(0)), listed, HALF_CENTIME))
    return verification(checks, "rows filtered and values added again in Python with decimals")


def _verify_duplicates(p: DuplicatesRequest, c: TableResult) -> Verification:
    table = _read(p.path, p.text, p.sheet, p.delimiter)
    indexes = [table.index(x) for x in p.columns] or list(range(len(table.header)))
    columns = [_normalised(table, i) for i in indexes]
    counts = Counter(zip(*columns, strict=True))
    repeated = [n for n in counts.values() if n > 1]
    return verification(
        [
            check("duplicate_groups", len(repeated), c.duplicate_groups or 0, EXACT),
            check("duplicate_rows", sum(n - 1 for n in repeated), c.duplicate_rows or 0, EXACT),
        ],
        "rows counted again in Python",
    )


def _verify_compare(p: CompareRequest, c: TableResult) -> Verification:
    first = _read(p.path, p.text, p.sheet, p.delimiter)
    second = _read(p.other_path, p.other_text, p.other_sheet, None)
    cmp = c.comparison
    if cmp is None:
        return verification([], "no comparison", conditions={"comparison present": False})
    pairs = [(first.index(k), second.index(k)) for k in p.key_columns]
    kinds = [_shared_kind(first, a, second, b) for a, b in pairs]

    def keys(table: _Table, side: int) -> dict[tuple[Any, ...], int]:
        cols = [_normalised(table, pair[side], kinds[n]) for n, pair in enumerate(pairs)]
        out: dict[tuple[Any, ...], int] = {}
        for r, key in enumerate(zip(*cols, strict=True)):
            out.setdefault(key, r)
        return out

    a, b = keys(first, 0), keys(second, 1)
    return verification(
        [
            check("matched", len(a.keys() & b.keys()), cmp.matched, EXACT),
            check("only_in_first", len(a.keys() - b.keys()), cmp.only_in_first, EXACT),
            check("only_in_second", len(b.keys() - a.keys()), cmp.only_in_second, EXACT),
            check("rows_first", len(first.rows), cmp.rows_first, EXACT),
            check("rows_second", len(second.rows), cmp.rows_second, EXACT),
        ],
        "keys of both files matched again in Python",
        conditions={
            "unchanged + changed = matched": cmp.unchanged + cmp.changed_rows == cmp.matched
        },
    )


def verify(params: VerifyInput) -> Verification:
    """Recompute the result of `analyze` in plain Python, without DuckDB."""
    p, c = params.request, params.computed
    if c.operation != p.operation:
        return verification([], "operation", conditions={"same operation": False})
    if isinstance(p, TotalsRequest):
        return _verify_totals(p, c)
    if isinstance(p, DuplicatesRequest):
        return _verify_duplicates(p, c)
    if isinstance(p, CompareRequest):
        return _verify_compare(p, c)
    rows = c.profile.rows if c.profile else -1
    return verification([check("rows", c.rows, rows, EXACT)], "profile row count")


# --------------------------------------------------------------------------- tool


def profile(p: ProfileRequest) -> TableResult:
    text = data._read_file(p.path, p.sheet, p.max_rows) if p.path is not None else p.text
    if p.path is None and p.sheet is not None:
        raise ToolError("A sheet can only be chosen in an Excel file")
    result = data.csv_profile(
        data.ProfileInput(text=text, delimiter=p.delimiter, max_rows=p.max_rows)
    )
    result.source = p.path or "<text>"
    return TableResult(
        operation="profile",
        source=result.source,
        rows=result.rows,
        method="Column types, statistics, missing values and duplicates of the whole table",
        profile=result,
        warnings=result.warnings,
    )


def analyze(params: AnalyzeInput) -> TableResult:
    """One question about a CSV or Excel table: profile, totals, duplicates or compare."""
    p = params.root
    if isinstance(p, ProfileRequest):
        return profile(p)
    if isinstance(p, TotalsRequest):
        return totals(p)
    if isinstance(p, DuplicatesRequest):
        return duplicates(p)
    return compare(p)


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "tables.analyze",
        description="Questions about a CSV or Excel table, selected by `operation`: profile "
        "(types, statistics, quality), totals (sum/count/mean/min/max per group and per "
        "month, quarter or year, with filters), duplicates, compare (two files by key).",
        filesystem=True,
    )(analyze)
    registry.tool(
        "tables.verify",
        description="Recompute a table result in plain Python (filters, sums, counts, keys).",
        filesystem=True,
    )(verify)
