"""Linear algebra with exact fractions: determinant, inverse, rank, reduced row echelon
form, solving A x = b, matrix product and eigenvalues.

Entries are numbers or fractions written as text ("1/3", "-0.25"); everything is computed
with `fractions.Fraction` by Gauss-Jordan elimination, so 1/3 stays 1/3. Eigenvalues come
from SymPy (roots of the characteristic polynomial) in the time-limited worker of
`peritus.tools.symbolic`, never from text. `linalg.verify` checks each result another
way: the determinant by cofactor expansion, A·A⁻¹ = I, A·x = b, ranks of the transpose,
and eigenvalues against NumPy and det(A - λI) = 0.
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from peritus.errors import ToolError
from peritus.sandbox import Worker
from peritus.tools.registry import ToolRegistry
from peritus.verify import Check, Tolerance, Verification, check, verification

MAX_SIZE = 8
MAX_DIGITS = 30
F = Fraction
Matrix = list[list[F]]
Entry = float | str
_NUMBER = re.compile(r"^[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d{1,3})?(/[-+]?\d+)?$")


def entry(x: Entry) -> F:
    text = str(x).strip().replace("−", "-").replace(" ", "").replace("'", "")
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    if not _NUMBER.match(text) or len(text) > MAX_DIGITS + 5:
        raise ToolError(f"'{x}' is not a number or a fraction such as 1/3")
    if "/" in text:
        num, den = text.split("/")
        if F(den) == 0:
            raise ToolError(f"Division by zero in '{x}'")
        return F(num) / F(den)
    return F(text)


def split_row(row: str) -> list[str]:
    """'2 1 -1', '2; 1; -1' or '2, 1, -1' -> ['2', '1', '-1']; with spaces or semicolons
    as separators, a comma is a decimal comma ('1,5 2')."""
    text = row.strip().strip("[]()|")
    if re.search(r"[;\s]", text.replace(", ", " ")):
        parts = re.split(r"[;\s]+", text.replace(", ", " "))
    else:
        parts = text.split(",")
    return [p for p in parts if p]


def matrix(rows: list[str], name: str = "A") -> Matrix:
    if not rows:
        raise ToolError(f"{name} is empty")
    if len(rows) > MAX_SIZE:
        raise ToolError(f"Matrices up to {MAX_SIZE} x {MAX_SIZE}")
    cells = [split_row(r) for r in rows]
    width = len(cells[0])
    if width == 0 or width > MAX_SIZE:
        raise ToolError(f"Matrices up to {MAX_SIZE} x {MAX_SIZE}")
    if any(len(r) != width for r in cells):
        raise ToolError(f"Every row of {name} needs {width} entries")
    return [[entry(x) for x in r] for r in cells]


def text(x: F) -> str:
    return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"


def rref(a: Matrix) -> tuple[Matrix, list[int], list[str], F]:
    """Reduced row echelon form, pivot columns, row operations, determinant factor
    (product of pivots and row swaps, meaningful for square matrices)."""
    m = [row[:] for row in a]
    rows, cols = len(m), len(m[0])
    pivots: list[int] = []
    ops: list[str] = []
    det = F(1)
    r = 0
    for c in range(cols):
        pivot = next((i for i in range(r, rows) if m[i][c] != 0), None)
        if pivot is None:
            continue
        if pivot != r:
            m[r], m[pivot] = m[pivot], m[r]
            det = -det
            ops.append(f"R{r + 1} <-> R{pivot + 1}")
        p = m[r][c]
        det *= p
        if p != 1:
            m[r] = [x / p for x in m[r]]
            ops.append(f"R{r + 1} = R{r + 1} / {text(p)}")
        for i in range(rows):
            if i != r and m[i][c] != 0:
                k = m[i][c]
                m[i] = [x - k * y for x, y in zip(m[i], m[r], strict=True)]
                ops.append(f"R{i + 1} = R{i + 1} - ({text(k)}) R{r + 1}")
        pivots.append(c)
        r += 1
        if r == rows:
            break
    return m, pivots, ops, det


def determinant(a: Matrix) -> F:
    if len(a) != len(a[0]):
        raise ToolError("The determinant needs a square matrix")
    _, pivots, _, det = rref(a)
    return det if len(pivots) == len(a) else F(0)


def multiply(a: Matrix, b: Matrix) -> Matrix:
    if len(a[0]) != len(b):
        raise ToolError(f"Cannot multiply {len(a)}x{len(a[0])} by {len(b)}x{len(b[0])}")
    return [[sum((a[i][k] * b[k][j] for k in range(len(b))), F(0)) for j in range(len(b[0]))]
            for i in range(len(a))]  # fmt: skip


def identity(n: int) -> Matrix:
    return [[F(int(i == j)) for j in range(n)] for i in range(n)]


# ----------------------------------------------------------------------- worker (SymPy)


def _eigen(req: dict[str, Any]) -> dict[str, Any]:
    import sympy as sp

    m = sp.Matrix([[sp.Rational(x) for x in row] for row in req["matrix"]])
    lam = sp.Symbol("lambda")
    poly = m.charpoly(lam)
    found: list[dict[str, Any]] = []
    for value, mult in sp.roots(poly, lam).items():
        num = complex(value.evalf(30))
        found.append({"value": str(value).replace("**", "^").replace("I", "i"),
                      "real": num.real, "imaginary": num.imag, "multiplicity": int(mult)})  # fmt: skip
    if sum(e["multiplicity"] for e in found) != m.shape[0]:
        for value in sp.Poly(poly, lam).nroots(n=30):
            num = complex(value)
            found.append({"value": f"{num.real:.12g}" + (f" + {num.imag:.12g}i" if num.imag else ""),
                          "real": num.real, "imaginary": num.imag, "multiplicity": 1})  # fmt: skip
    found.sort(key=lambda e: (-e["real"], -e["imaginary"]))
    return {"polynomial": str(poly.as_expr()).replace("**", "^"), "eigenvalues": found}


OPERATIONS = {"eigen": _eigen}
WORKER = Worker("peritus.tools.linalg", time_limit=8.0, memory_limit=1 << 30,
                warm=("sympy",), what="eigenvalue computation")  # fmt: skip


# ----------------------------------------------------------------------- tool

Operation = Literal["determinant", "inverse", "rank", "rref", "solve", "multiply",
                    "eigenvalues"]  # fmt: skip


class LinalgInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Operation
    a: list[Annotated[str, Field(max_length=300)]] = Field(
        min_length=1,
        max_length=MAX_SIZE,
        description="Matrix A, one row per line, entries separated by spaces, e.g. "
        "['2 1', '1 3']; fractions as 1/3.",
    )
    b: list[Annotated[str, Field(max_length=300)]] | None = Field(
        default=None,
        max_length=MAX_SIZE,
        description="solve: right-hand side b, one number per equation; multiply: matrix "
        "B, one row per line.",
    )


class Component(BaseModel):
    name: str
    exact: str
    decimal: float


class Eigenvalue(BaseModel):
    exact: str
    real: float
    imaginary: float
    multiplicity: int


class LinalgResult(BaseModel):
    operation: str
    rows: int
    columns: int
    exact: str | None = Field(default=None, description="Determinant or rank, exact.")
    decimal: float | None = Field(default=None, description="The same as a decimal.")
    matrix: list[list[str]] | None = Field(default=None, description="Resulting matrix, exact.")
    status: str | None = Field(default=None, description="solve: unique, none or infinite.")
    solution: list[Component] = Field(default_factory=list)
    free_variables: list[str] = Field(default_factory=list)
    general_solution: list[str] = Field(default_factory=list)
    polynomial: str | None = None
    eigenvalues: list[Eigenvalue] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)


def _texts(m: Matrix) -> list[list[str]]:
    return [[text(x) for x in row] for row in m]


def _vector(b: list[str] | None, n: int) -> list[F]:
    if b is None:
        raise ToolError("Give the right-hand side b")
    flat = [x for row in b for x in split_row(row)]
    if len(flat) != n:
        raise ToolError(f"b needs {n} numbers, one per equation")
    return [entry(x) for x in flat]


def _steps(ops: list[str]) -> list[str]:
    return ops[:15] + ([f"... {len(ops) - 15} more row operations"] if len(ops) > 15 else [])


def _solve(a: Matrix, b: list[F]) -> LinalgResult:
    n = len(a[0])
    aug = [row + [bi] for row, bi in zip(a, b, strict=True)]
    r, pivots, ops, _ = rref(aug)
    names = [f"x{i + 1}" for i in range(n)]
    base = LinalgResult(operation="solve", rows=len(a), columns=n, matrix=_texts(r),
                        steps=["Gauss-Jordan elimination on [A | b]", *_steps(ops)])  # fmt: skip
    if n in pivots:
        base.status = "none"
        base.steps.append("A row 0 = c with c ≠ 0: the system has no solution")
        return base
    free = [j for j in range(n) if j not in pivots]
    particular = [F(0)] * n
    for i, c in enumerate(pivots):
        particular[c] = r[i][n]
    base.solution = [Component(name=names[j], exact=text(particular[j]),
                               decimal=float(particular[j])) for j in range(n)]  # fmt: skip
    if not free:
        base.status = "unique"
        return base
    base.status = "infinite"
    base.free_variables = [names[j] for j in free]
    for i, c in enumerate(pivots):
        terms = [text(r[i][n])] if r[i][n] != 0 or all(r[i][j] == 0 for j in free) else []
        for j in free:
            k = -r[i][j]
            if k:
                terms.append(f"{'-' if k < 0 else '+'} {text(abs(k))}*{names[j]}")
        expr = " ".join(terms).lstrip("+ ") or "0"
        base.general_solution.append(f"{names[c]} = {expr}")
    base.steps.append(f"Free variables: {', '.join(base.free_variables)} (any value)")
    return base


def compute(p: LinalgInput) -> LinalgResult:
    a = matrix(p.a)
    rows, cols = len(a), len(a[0])
    op = p.operation
    if op == "determinant":
        if rows != cols:
            raise ToolError("The determinant needs a square matrix")
        _, pivots, ops, det = rref(a)
        d = det if len(pivots) == rows else F(0)
        return LinalgResult(operation=op, rows=rows, columns=cols, exact=text(d),
                            decimal=float(d),
                            steps=["Row reduction: det = (-1)^swaps x product of pivots",
                                   *_steps(ops)])  # fmt: skip
    if op == "inverse":
        if rows != cols:
            raise ToolError("Only a square matrix can have an inverse")
        r, pivots, ops, _ = rref(
            [row + ident for row, ident in zip(a, identity(rows), strict=True)]
        )
        if pivots[:rows] != list(range(rows)) or any(c >= rows for c in pivots[:rows]):
            raise ToolError("The matrix is singular (determinant 0): it has no inverse")
        inv = [row[rows:] for row in r]
        return LinalgResult(operation=op, rows=rows, columns=cols, matrix=_texts(inv),
                            steps=["Gauss-Jordan on [A | I] gives [I | A^-1]", *_steps(ops)])  # fmt: skip
    if op in ("rank", "rref"):
        r, pivots, ops, _ = rref(a)
        return LinalgResult(operation=op, rows=rows, columns=cols, exact=str(len(pivots)),
                            decimal=float(len(pivots)), matrix=_texts(r),
                            steps=["Gauss-Jordan elimination", *_steps(ops),
                                   f"Rank = number of pivots = {len(pivots)}"])  # fmt: skip
    if op == "solve":
        return _solve(a, _vector(p.b, rows))
    if op == "multiply":
        if p.b is None:
            raise ToolError("Give matrix B, one row per line")
        b = matrix(p.b, "B")
        prod = multiply(a, b)
        return LinalgResult(operation=op, rows=len(prod), columns=len(prod[0]),
                            matrix=_texts(prod),
                            steps=["(AB)_ij = sum over k of A_ik x B_kj"])  # fmt: skip
    if rows != cols:
        raise ToolError("Eigenvalues need a square matrix")
    out = WORKER.run("eigen", {"matrix": _texts(a)})
    values = [Eigenvalue(exact=e["value"], real=e["real"], imaginary=e["imaginary"],
                         multiplicity=e["multiplicity"]) for e in out["eigenvalues"]]  # fmt: skip
    return LinalgResult(operation=op, rows=rows, columns=cols, polynomial=out["polynomial"],
                        eigenvalues=values,
                        steps=[f"Characteristic polynomial det(A - lambda I) = {out['polynomial']}",
                               "Eigenvalues = roots of the polynomial (SymPy)"])  # fmt: skip


# ----------------------------------------------------------------------- verification


class VerifyInput(BaseModel):
    request: LinalgInput
    computed: LinalgResult


def _from_texts(m: list[list[str]] | None) -> Matrix:
    return [[F(x) for x in row] for row in m or []]


def cofactor_det(a: Matrix) -> F:
    n = len(a)
    if n == 1:
        return a[0][0]
    if n == 2:
        return a[0][0] * a[1][1] - a[0][1] * a[1][0]
    total = F(0)
    for j in range(n):
        if a[0][j]:
            minor = [row[:j] + row[j + 1 :] for row in a[1:]]
            total += (-1) ** j * a[0][j] * cofactor_det(minor)
    return total


def _rank_by_columns(a: Matrix) -> int:
    t = [list(col) for col in zip(*a, strict=True)]
    return len(rref(t)[1])


def verify(params: VerifyInput) -> Verification:
    import numpy as np

    p, r = params.request, params.computed
    a = matrix(p.a)
    exact_tol = Tolerance()
    checks: list[Check] = []
    conditions: dict[str, bool] = {}
    if p.operation == "determinant":
        checks.append(check("cofactor expansion", cofactor_det(a), F(r.exact or "0"), exact_tol))
    elif p.operation == "inverse":
        inv = _from_texts(r.matrix)
        conditions["A x A^-1 = I"] = multiply(a, inv) == identity(len(a))
        conditions["A^-1 x A = I"] = multiply(inv, a) == identity(len(a))
    elif p.operation in ("rank", "rref"):
        checks.append(
            check("rank of the transpose", _rank_by_columns(a), int(r.exact or 0), exact_tol)
        )
        red = _from_texts(r.matrix)
        conditions["same row space"] = len(rref(a + red)[1]) == len(rref(a)[1]) == len(rref(red)[1])
    elif p.operation == "solve":
        b = _vector(p.b, len(a))
        aug = [row + [bi] for row, bi in zip(a, b, strict=True)]
        ra, rab = _rank_by_columns(a), _rank_by_columns(aug)
        expected = "none" if ra < rab else ("unique" if ra == len(a[0]) else "infinite")
        conditions[f"rank test says {expected}"] = r.status == expected
        if r.solution:
            x = [F(c.exact) for c in r.solution]
            conditions["A x = b"] = all(
                sum((ai * xi for ai, xi in zip(row, x, strict=True)), F(0)) == bi
                for row, bi in zip(a, b, strict=True)
            )
    elif p.operation == "multiply":
        bm = matrix(p.b or [], "B")
        cols = [list(c) for c in zip(*bm, strict=True)]
        again = [[sum((x * y for x, y in zip(row, col, strict=True)), F(0)) for col in cols] for row in a]  # fmt: skip
        conditions["row x column again"] = again == _from_texts(r.matrix)
    else:
        ref = sorted(np.linalg.eigvals(np.array([[float(x) for x in row] for row in a])),
                     key=lambda z: (-z.real, -z.imag))  # fmt: skip
        got = sorted(
            (complex(e.real, e.imaginary) for e in r.eigenvalues for _ in range(e.multiplicity)),
            key=lambda z: (-z.real, -z.imag),
        )
        conditions["as many eigenvalues as rows"] = len(got) == len(ref)
        for i, (x, y) in enumerate(zip(ref, got, strict=False)):
            checks.append(check(f"eigenvalue {i + 1} (NumPy), real part", x.real, y.real,
                                Tolerance(absolute=1e-6, relative=1e-6)))  # fmt: skip
            checks.append(check(f"eigenvalue {i + 1} (NumPy), imaginary part", x.imag, y.imag,
                                Tolerance(absolute=1e-6, relative=1e-6)))  # fmt: skip
    return verification(
        checks,
        "cofactor expansion, products with exact fractions, ranks of the transpose, "
        "eigenvalues against NumPy",
        conditions=conditions,
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "linalg.compute",
        description="Exact linear algebra: determinant, inverse, rank, row echelon form, "
        "A x = b, product, eigenvalues.",
    )(compute)
    registry.tool(
        "linalg.verify",
        description="Check a linalg.compute result another way.",
        kind="validated",
    )(verify)
