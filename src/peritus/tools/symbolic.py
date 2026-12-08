"""Symbolic mathematics with SymPy: equations, derivatives, integrals and limits.

The model only writes an expression as text ("2x^2 - 3x - 5 = 0"). It is read by a small
parser written here, which builds SymPy objects from an allowlist of operators, functions
and names. SymPy's own readers (`sympify`, `parse_expr`) are never given the text, because
they call Python's `eval`.

Some SymPy operations can run for a very long time (`solve`, `integrate`). All of them run
in a separate worker process that is killed after `TIME_LIMIT_S` seconds and limited in
memory where the system allows it. Every result is checked a second way: solutions are
substituted back into the equations, derivatives and integrals are compared with numerical
differentiation and quadrature (mpmath), limits with numerical extrapolation.
"""

from __future__ import annotations

import contextlib
import multiprocessing
import re
import sys
import threading
from dataclasses import dataclass
from fractions import Fraction
from multiprocessing.connection import Connection
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from peritus.errors import ToolError
from peritus.tools.registry import ToolRegistry
from peritus.verify import Tolerance, Verification, check, verification

MAX_CHARS = 300
MAX_TOKENS = 200
MAX_DEPTH = 30
MAX_EXPONENT = 100
MAX_DIGITS = 30
MAX_UNKNOWNS = 4
MAX_STEPS = 12
TIME_LIMIT_S = 8.0
MEMORY_LIMIT = 1 << 30  # bytes, POSIX only

# name -> (SymPy attribute, min args, max args)
FUNCTIONS: dict[str, tuple[str, int, int]] = {
    "sin": ("sin", 1, 1),
    "cos": ("cos", 1, 1),
    "tan": ("tan", 1, 1),
    "asin": ("asin", 1, 1),
    "acos": ("acos", 1, 1),
    "atan": ("atan", 1, 1),
    "sinh": ("sinh", 1, 1),
    "cosh": ("cosh", 1, 1),
    "tanh": ("tanh", 1, 1),
    "exp": ("exp", 1, 1),
    "ln": ("log", 1, 1),
    "log": ("log", 2, 2),  # log(x, base): "log" alone means ln or log10 depending on school
    "log10": ("log", 1, 1),
    "log2": ("log", 1, 1),
    "sqrt": ("sqrt", 1, 1),
    "root": ("root", 2, 2),
    "abs": ("Abs", 1, 1),
}
CONSTANTS = {"pi": "pi", "π": "pi", "e": "E"}
# One letter with an optional index (x, x1, v_0) or a Greek letter name.
GREEK = (
    "alpha", "beta", "gamma", "delta", "epsilon", "theta", "lambda", "mu", "nu", "rho",
    "sigma", "tau", "phi", "omega",
)  # fmt: skip
_VARIABLE = re.compile(r"^(?:[A-Za-z](?:_?\d{1,2})?|" + "|".join(GREEK) + ")$")

_TOKEN = re.compile(
    r"\s*(?:(?P<num>\d{1,3}(?:'\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*|π)|(?P<op>\*\*|[-+*/^(),=²³√]))"
)
_TYPOGRAPHY = str.maketrans(
    {"−": "-", "–": "-", "·": "*", "⋅": "*", "×": "*",
     "÷": "/", "’": "'", " ": " ", " ": " ", " ": " "}
)  # fmt: skip
Name = Annotated[str, Field(pattern=_VARIABLE.pattern, max_length=10)]


# --------------------------------------------------------------------------- parser


@dataclass(frozen=True)
class Node:
    kind: str  # "num", "var", "const", "neg", "bin", "call"
    value: Any = None
    args: tuple[Node, ...] = ()


def tokenize(text: str) -> list[tuple[str, str]]:
    if len(text) > MAX_CHARS:
        raise ToolError(f"Expression longer than {MAX_CHARS} characters")
    text = text.translate(_TYPOGRAPHY).strip()
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ToolError(f"Unexpected character at position {pos}: {text[pos : pos + 10]!r}")
        kind = m.lastgroup or ""
        value = m[kind]
        if value in ("²", "³"):
            tokens += [("op", "^"), ("num", "2" if value == "²" else "3")]
        else:
            tokens.append((kind, "^" if value == "**" else value))
        pos = m.end()
    if not tokens:
        raise ToolError("Empty expression")
    if len(tokens) > MAX_TOKENS:
        raise ToolError(f"Expression has more than {MAX_TOKENS} tokens")
    return tokens


class _Parser:
    """Recursive descent with implicit multiplication ("2x", "3(x+1)", "(x-1)(x+1)")."""

    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.tokens, self.i, self.depth = tokens, 0, 0

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def peek_value(self) -> str | None:
        tok = self.peek()
        return tok[1] if tok else None

    def take(self, expected: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None:
            raise ToolError("Expression ends too early")
        if expected is not None and tok[1] != expected:
            raise ToolError(f"Expected '{expected}' but found '{tok[1]}'")
        self.i += 1
        return tok

    def parse(self) -> Node:
        node = self.expr()
        if self.i != len(self.tokens):
            raise ToolError(f"Unexpected '{self.tokens[self.i][1]}'")
        return node

    def nest(self) -> None:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ToolError("Expression nested too deeply")

    def expr(self) -> Node:
        self.nest()
        node = self.term()
        while self.peek_value() in ("+", "-"):
            op = self.take()[1]
            node = Node("bin", op, (node, self.term()))
        self.depth -= 1
        return node

    def starts_factor(self) -> bool:
        tok = self.peek()
        if tok is None:
            return False
        return tok[0] in ("num", "name") or tok[1] in ("(", "√")

    def term(self) -> Node:
        node = self.unary()
        while True:
            value = self.peek_value()
            if value in ("*", "/"):
                self.take()
                node = Node("bin", value, (node, self.unary()))
            elif self.starts_factor():
                prev = self.tokens[self.i - 1]
                if prev[0] == "num" and self.peek() is not None and self.tokens[self.i][0] == "num":
                    raise ToolError("Two numbers in a row: write an operator between them")
                node = Node("bin", "*", (node, self.power()))
            else:
                return node

    def unary(self) -> Node:
        if self.peek_value() in ("-", "+"):
            op = self.take()[1]
            self.nest()
            inner = self.unary()
            self.depth -= 1
            return Node("neg", None, (inner,)) if op == "-" else inner
        return self.power()

    def power(self) -> Node:
        base = self.atom()
        if self.peek_value() == "^":
            self.take()
            self.nest()
            exponent = self.unary()  # right-associative; 2^-1 allowed
            self.depth -= 1
            return Node("bin", "^", (base, exponent))
        return base

    def call(self, name: str) -> Node:
        attr, lo, hi = FUNCTIONS[name]
        self.take("(")
        args = [self.expr()]
        while self.peek_value() == ",":
            self.take()
            args.append(self.expr())
        self.take(")")
        if not lo <= len(args) <= hi:
            if name == "log":
                raise ToolError("Write ln(x) for the natural logarithm or log(x, 10)")
            raise ToolError(f"{name}() takes {lo} to {hi} arguments")
        if name == "log10":
            args.append(Node("num", Fraction(10)))
        if name == "log2":
            args.append(Node("num", Fraction(2)))
        return Node("call", attr, tuple(args))

    def atom(self) -> Node:
        kind, value = self.take()
        if kind == "num":
            digits = value.replace("'", "").replace(".", "")
            if len(digits) > MAX_DIGITS:
                raise ToolError(f"Number with more than {MAX_DIGITS} digits")
            return Node("num", Fraction(value.replace("'", "")))
        if value == "√":
            self.nest()
            inner = self.power()
            self.depth -= 1
            return Node("call", "sqrt", (inner,))
        if kind == "name":
            if value in FUNCTIONS:
                if self.peek_value() != "(":
                    raise ToolError(f"Write {value}(...) with parentheses")
                return self.call(value)
            if value in CONSTANTS:
                return Node("const", CONSTANTS[value])
            if not _VARIABLE.match(value):
                raise ToolError(
                    f"Unknown name '{value}': variables are one letter (x, y, v_0) or a "
                    "Greek letter; write products with * (x*y)"
                )
            return Node("var", value)
        if value == "(":
            node = self.expr()
            self.take(")")
            return node
        raise ToolError(f"Unexpected '{value}'")


def parse(text: str) -> Node:
    return _Parser(tokenize(text)).parse()


def parse_equation(text: str) -> tuple[Node, Node]:
    """`lhs = rhs`; an expression without `=` means `expression = 0`."""
    tokens = tokenize(text)
    splits = [i for i, t in enumerate(tokens) if t[1] == "="]
    if len(splits) > 1:
        raise ToolError("An equation has one '=' sign: give each equation separately")
    if not splits:
        return _Parser(tokens).parse(), Node("num", Fraction(0))
    k = splits[0]
    if k == 0 or k == len(tokens) - 1:
        raise ToolError("Equation side is empty")
    return _Parser(tokens[:k]).parse(), _Parser(tokens[k + 1 :]).parse()


def _no_equals(text: str) -> Node:
    if "=" in text:
        raise ToolError("Give an expression without '='")
    return parse(text)


def variables_of(node: Node) -> set[str]:
    if node.kind == "var":
        return {str(node.value)}
    found: set[str] = set()
    for a in node.args:
        found |= variables_of(a)
    return found


# --------------------------------------------------------------------------- SymPy (worker)
# Everything below that touches SymPy runs inside the worker process only.


def _sympy(node: Node, sp: Any) -> Any:
    if node.kind == "num":
        f: Fraction = node.value
        return sp.Rational(f.numerator, f.denominator)
    if node.kind == "var":
        return sp.Symbol(node.value)
    if node.kind == "const":
        return getattr(sp, node.value)
    if node.kind == "neg":
        return -_sympy(node.args[0], sp)
    if node.kind == "call":
        args = [_sympy(a, sp) for a in node.args]
        return getattr(sp, node.value)(*args)
    a, b = (_sympy(x, sp) for x in node.args)
    op = node.value
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        if b == 0:
            raise ToolError("Division by zero")
        return a / b
    if b.is_Number and abs(b) > MAX_EXPONENT:
        raise ToolError(f"Exponent larger than {MAX_EXPONENT}")
    if a == 0 and b.is_Number and b < 0:
        raise ToolError("Division by zero")
    return a**b


_PRINTED = [
    (re.compile(r"\*\*"), "^"),
    (re.compile(r"\blog\("), "ln("),  # SymPy prints the natural logarithm as log(x)
    (re.compile(r"\bAbs\("), "abs("),
    (re.compile(r"\bE\b"), "e"),
]


def _text(expr: Any) -> str:
    """SymPy's printout in the grammar of this parser, so a result can be read back."""
    text = str(expr)
    for pattern, repl in _PRINTED:
        text = pattern.sub(repl, text)
    return text


def _float(expr: Any) -> float | None:
    value = expr.evalf(30)
    if not value.is_real or not value.is_finite or not value.is_number:
        return None
    return float(value)


def _steps(lines: list[str]) -> list[str]:
    return lines[:MAX_STEPS]


def _solve(req: dict[str, Any]) -> dict[str, Any]:
    import sympy as sp

    pairs = [parse_equation(e) for e in req["equations"]]
    exprs = [_sympy(lhs, sp) - _sympy(rhs, sp) for lhs, rhs in pairs]
    names = sorted(set().union(*(variables_of(lhs) | variables_of(rhs) for lhs, rhs in pairs)))
    unknowns: list[str] = req.get("unknowns") or names
    if not unknowns:
        raise ToolError("The equation has no unknown")
    if len(unknowns) > len(exprs):
        raise ToolError(
            f"{len(exprs)} equation(s) for {len(unknowns)} unknowns {unknowns}: name the "
            "unknown(s) to solve for, the other letters are kept as parameters"
        )
    missing = [u for u in unknowns if u not in names]
    if missing:
        raise ToolError(f"Unknown(s) {missing} do not appear in the equations")
    syms = [sp.Symbol(u) for u in unknowns]
    steps: list[str] = []
    out: dict[str, Any] = {
        "unknowns": unknowns,
        "degree": None,
        "discriminant": None,
        "solutions": [],
        "solution_sets": 0,
        "complex_solutions": [],
        "infinite": False,
        "general_solution": None,
        "excluded": [],
    }
    if len(exprs) == 1 and len(syms) == 1:
        _solve_one(sp, exprs[0], syms[0], out, steps)
    else:
        _solve_system(sp, exprs, syms, out, steps)
    out["kind"] = out.get("kind", "other")
    out["steps"] = _steps(steps)
    out["exact"] = all("CRootOf" not in s["exact"] for s in out["solutions"])
    return out


def _solve_one(sp: Any, expr: Any, x: Any, out: dict[str, Any], steps: list[str]) -> None:
    combined = sp.together(sp.expand(expr))
    num, den = sp.fraction(combined)
    num = sp.expand(num)
    params = sorted(str(s) for s in num.free_symbols - {x})
    # Zeros of every denominator of the equation as written: SymPy may cancel a common
    # factor ((x - 1)/(x - 1) = 1) and lose them.
    poles = [p.base for p in expr.atoms(sp.Pow) if p.exp.is_negative and p.base.has(x)]
    excluded: list[Any] = []
    if den.has(x) or poles:
        zeros: set[Any] = set()
        for d in [den, *poles]:
            if d.has(x) and d.is_polynomial(x):
                zeros |= set(sp.solveset(d, x, sp.S.Complexes) & sp.S.Reals)
        excluded = sorted(zeros, key=sp.default_sort_key)
        out["excluded"] = [_text(v) for v in excluded]
        if den.has(x):
            steps.append(f"Same denominator: ({_text(num)}) / ({_text(den)}) = 0")
        if excluded:
            steps.append(
                f"Excluded values (denominator zero): {x} ≠ {', '.join(map(_text, excluded))}"
            )
    if num.is_polynomial(x):
        poly = sp.Poly(num, x)
        degree = max(poly.degree(), 0)  # the zero polynomial has degree -oo
        out["kind"] = "rational" if den.has(x) or poles else "polynomial"
        out["degree"] = degree
        if degree == 0:
            if num == 0:
                out["infinite"] = True
                out["general_solution"] = f"every {x}" + (
                    f" except {', '.join(map(_text, excluded))}" if excluded else ""
                )
                steps.append("Both sides are equal for every value: infinitely many solutions")
            else:
                steps.append(
                    f"The equation reduces to {_text(num)} = 0, which is false: no solution"
                )
            return
        steps.append(f"All terms on one side: {_text(num)} = 0 (degree {degree})")
        coeffs = poly.all_coeffs()
        if degree == 1:
            a, b = coeffs
            steps.append(f"{x} = -({_text(b)}) / ({_text(a)})")
        elif degree == 2:
            a, b, c = coeffs
            disc = sp.expand(b**2 - 4 * a * c)
            out["discriminant"] = _float(disc) if not params else None
            steps.append(f"a = {_text(a)}, b = {_text(b)}, c = {_text(c)}")
            steps.append(f"Discriminant b^2 - 4ac = {_text(disc)}")
            steps.append(f"{x} = (-b ± sqrt(discriminant)) / (2a)")
        else:
            factored = sp.factor(num)
            if factored != num:
                steps.append(f"Factored: {_text(factored)} = 0")
        roots = sp.roots(poly, multiple=True) if not params else []
        if params or len(roots) != degree:
            found = sp.solve(num, x)
            roots = list(found) if found else [sp.CRootOf(poly, i) for i in range(degree)]
        values = sorted(set(roots), key=sp.default_sort_key)
        values = [v for v in values if not any(sp.simplify(v - e) == 0 for e in excluded)]
        _assign(sp, [{x: v} for v in values], out, params)
        if not values and not params:
            steps.append("No solution")
        return
    out["kind"] = "other"
    found = sp.solveset(combined, x, sp.S.Reals)
    if isinstance(found, sp.FiniteSet):
        values = sorted(found, key=sp.default_sort_key)
        steps.append(f"Solved {_text(combined)} = 0 over the real numbers")
        _assign(sp, [{x: v} for v in values], out, params)
    elif found == sp.S.EmptySet:
        steps.append("No real solution")
    elif isinstance(found, sp.ConditionSet):
        raise ToolError("No exact method found for this equation")
    else:
        general = _general(sp, found, x)
        if general is None:
            raise ToolError("The solution set cannot be stated as a list or a periodic formula")
        out["infinite"] = True
        out["general_solution"] = general
        steps.append(f"Infinitely many solutions: {general}")


def _general(sp: Any, found: Any, x: Any) -> str | None:
    """Periodic solutions as "x = 2*n*pi; x = 2*n*pi + pi (n integer)"."""
    parts = found.args if isinstance(found, sp.Union) else (found,)
    pieces = []
    for part in parts:
        if not isinstance(part, sp.ImageSet) or part.base_sets != (sp.S.Integers,):
            return None
        (var,) = part.lamda.variables
        pieces.append(f"{x} = {_text(part.lamda.expr.subs(var, sp.Symbol('n')))}")
    return "; ".join(pieces) + " (n integer)"


def _solve_system(
    sp: Any, exprs: list[Any], syms: list[Any], out: dict[str, Any], steps: list[str]
) -> None:
    linear = all(
        sp.Poly(sp.expand(e), *syms).total_degree() <= 1
        for e in exprs
        if sp.expand(e).is_polynomial(*syms)
    )
    linear = linear and all(sp.expand(e).is_polynomial(*syms) for e in exprs)
    params = sorted(str(s) for e in exprs for s in e.free_symbols - set(syms))
    if linear:
        out["kind"] = "linear_system"
        matrix, vector = sp.linear_eq_to_matrix([sp.expand(e) for e in exprs], syms)
        steps.append(f"Linear system: {len(exprs)} equations, {len(syms)} unknowns")
        if matrix.shape[0] == matrix.shape[1]:
            det = matrix.det()
            steps.append(f"Determinant of the coefficients = {_text(det)}")
        found = sp.linsolve((matrix, vector), *syms)
    else:
        out["kind"] = "nonlinear_system"
        steps.append(f"Non-linear system: {len(exprs)} equations, {len(syms)} unknowns")
        found = sp.nonlinsolve(exprs, syms)
    if not isinstance(found, sp.FiniteSet):
        raise ToolError("No exact method found for this system")
    sets = list(found)
    if any(any(s.free_symbols & set(syms) for s in tup) for tup in sets):
        out["infinite"] = True
        out["general_solution"] = ", ".join(
            f"({', '.join(f'{u} = {_text(v)}' for u, v in zip(syms, tup, strict=True))})"
            for tup in sets
        )
        steps.append("Infinitely many solutions")
        return
    if not sets:
        steps.append("No solution")
    _assign(sp, [dict(zip(syms, tup, strict=True)) for tup in sets], out, params)


def _assign(sp: Any, sets: list[dict[Any, Any]], out: dict[str, Any], params: list[str]) -> None:
    real_sets = []
    for s in sets:
        values = {k: sp.nsimplify(v) if v.is_Float else v for k, v in s.items()}
        if params or all(
            v.is_real is not False and (_float(v) is not None) for v in values.values()
        ):
            real_sets.append(values)
        else:
            out["complex_solutions"].append(
                ", ".join(f"{k} = {_text(sp.simplify(v))}" for k, v in values.items())
            )
    for i, values in enumerate(real_sets):
        for k, v in values.items():
            out["solutions"].append(
                {"set": i + 1, "variable": str(k), "exact": _text(v), "decimal": _float(v)}
            )
    out["solution_sets"] = len(real_sets)


def _calculus(req: dict[str, Any]) -> dict[str, Any]:
    import sympy as sp

    tree = _no_equals(req["expression"])
    f = _sympy(tree, sp)
    x = sp.Symbol(_variable(tree, req.get("variable")))
    op = req["operation"]
    steps: list[str] = []
    value: Any = None
    if op == "derivative":
        order = int(req.get("order") or 1)
        result = f
        for k in range(1, order + 1):
            terms = sp.Add.make_args(sp.expand(result)) if result.is_Add else [result]
            if len(terms) > 1 and len(terms) <= 6:
                parts = ", ".join(f"d/d{x}({_text(t)}) = {_text(sp.diff(t, x))}" for t in terms)
                steps.append(f"Term by term: {parts}")
            result = sp.simplify(sp.diff(result, x))
            steps.append(f"Derivative {k}: {_text(result)}")
        if not result.free_symbols:
            value = result
    elif op == "integral":
        antiderivative = sp.integrate(f, x)
        if antiderivative.has(sp.Integral):
            raise ToolError("No closed form found for this integral")
        antiderivative = sp.simplify(antiderivative)
        terms = sp.Add.make_args(sp.expand(f))
        if 1 < len(terms) <= 6:
            parts = ", ".join(f"∫{_text(t)} d{x} = {_text(sp.integrate(t, x))}" for t in terms)
            steps.append(f"Term by term: {parts}")
        steps.append(f"Antiderivative F({x}) = {_text(antiderivative)}")
        lower, upper = req.get("lower"), req.get("upper")
        if (lower is None) != (upper is None):
            raise ToolError("A definite integral needs both a lower and an upper bound")
        if lower is None:
            result = antiderivative
            steps.append(f"Indefinite integral: F({x}) + C")
        else:
            a, b = _bound(str(lower), sp), _bound(str(upper), sp)
            result = sp.simplify(sp.integrate(f, (x, a, b)))
            if result.has(sp.Integral):
                raise ToolError("No closed form found for this integral")
            if a.is_finite and b.is_finite:
                steps.append(
                    f"F({_text(b)}) - F({_text(a)}) = {_text(antiderivative.subs(x, b))} - "
                    f"({_text(antiderivative.subs(x, a))}) = {_text(result)}"
                )
            else:
                steps.append(f"Improper integral from {_text(a)} to {_text(b)} = {_text(result)}")
            value = result
    else:
        point = _bound(req["point"], sp)
        direction = req.get("direction") or "both"
        direct = f.subs(x, point) if point.is_finite else None
        if (
            direct is not None
            and direct.is_finite
            and direct.is_number
            and not direct.has(sp.zoo, sp.nan)
        ):
            steps.append(f"Direct substitution {x} = {_text(point)}: {_text(direct)}")
        elif point.is_finite:
            steps.append(
                f"Direct substitution {x} = {_text(point)} is undefined (indeterminate form)"
            )
        dirs = {"both": "+-", "left": "-", "right": "+"}[direction]
        result = sp.limit(f, x, point, dirs) if point.is_finite else sp.limit(f, x, point)
        if result.has(sp.Limit) or result is sp.nan:
            raise ToolError("No limit found")
        steps.append(f"Limit = {_text(result)}")
        value = result
    return {
        "variable": str(x),
        "result": _text(result),
        "decimal": _float(value) if value is not None else None,
        "steps": _steps(steps),
    }


def _bound(text: str, sp: Any) -> Any:
    t = text.strip().lower()
    if t in ("oo", "inf", "infinity", "+oo", "+inf", "∞", "+∞"):
        return sp.oo
    if t in ("-oo", "-inf", "-infinity", "-∞"):
        return -sp.oo
    tree = _no_equals(text)
    if variables_of(tree):
        raise ToolError(f"Bound '{text}' must be a number")
    return _sympy(tree, sp)


def _variable(tree: Node, given: str | None) -> str:
    names = variables_of(tree)
    if given:
        return given
    if len(names) == 1:
        return names.pop()
    if "x" in names:
        return "x"
    raise ToolError(f"Name the variable: the expression uses {sorted(names) or 'none'}")


# ----------------------------------------------------------------- numeric checks (worker)


def _mp(node: Node, env: dict[str, Any], mpmath: Any) -> Any:
    if node.kind == "num":
        f: Fraction = node.value
        return mpmath.mpf(f.numerator) / f.denominator
    if node.kind == "var":
        if node.value not in env:
            raise ToolError(f"No value for '{node.value}'")
        return env[node.value]
    if node.kind == "const":
        return mpmath.pi if node.value == "pi" else mpmath.e
    if node.kind == "neg":
        return -_mp(node.args[0], env, mpmath)
    if node.kind == "call":
        args = [_mp(a, env, mpmath) for a in node.args]
        name = node.value
        if name == "log":
            return mpmath.log(args[0]) if len(args) == 1 else mpmath.log(args[0], args[1])
        if name == "root":
            return mpmath.root(args[0], int(args[1]))
        if name == "Abs":
            return abs(args[0])
        return getattr(mpmath, name)(*args)
    a, b = (_mp(x, env, mpmath) for x in node.args)
    op = node.value
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        return a / b
    return mpmath.power(a, b)


def _sample_points(mpmath: Any, fn: Any) -> list[Any]:
    points = []
    for p in ("0.37", "1.29", "2.71", "-0.83", "4.1", "-2.3"):
        x = mpmath.mpf(p)
        try:
            y = fn(x)
        except (ZeroDivisionError, ValueError, ToolError):
            continue
        if mpmath.isfinite(y) and mpmath.im(y) == 0:
            points.append(x)
        if len(points) == 3:
            break
    return points


def _verify_calculus(req: dict[str, Any]) -> dict[str, Any]:
    import mpmath

    request, computed = req["request"], req["computed"]
    var = computed["variable"]
    f_tree = parse(request["expression"])
    checks: list[dict[str, Any]] = []
    conditions: dict[str, bool] = {}
    with mpmath.workdps(30):

        def f(t: Any) -> Any:
            return _mp(f_tree, {var: t}, mpmath)

        op = request["operation"]
        if op == "derivative" or (op == "integral" and request.get("lower") is None):
            g_tree = parse(computed["result"])

            def g(t: Any) -> Any:
                return _mp(g_tree, {var: t}, mpmath)

            base, other = (f, g) if op == "derivative" else (g, f)
            order = int(request.get("order") or 1) if op == "derivative" else 1
            points = _sample_points(mpmath, lambda t: base(t) + other(t))
            conditions["function defined at sample points"] = bool(points)
            for p in points:
                expected = mpmath.diff(base, p, order)
                checks.append(
                    {"name": f"numerical derivative at {var} = {mpmath.nstr(p, 4)}",
                     "expected": float(mpmath.re(expected)), "actual": float(mpmath.re(other(p)))}
                )  # fmt: skip
        elif op == "integral":
            a, b = (_mp_bound(request[k], mpmath) for k in ("lower", "upper"))
            expected = mpmath.quad(f, [a, b])
            checks.append(
                {"name": "numerical quadrature", "expected": float(mpmath.re(expected)),
                 "actual": computed["decimal"]}
            )  # fmt: skip
        else:
            point = _mp_bound(request["point"], mpmath)
            direction = request.get("direction") or "both"
            sides = {"both": (1, -1), "left": (-1,), "right": (1,)}[direction]
            if computed["decimal"] is None:  # infinite limit: values grow without bound
                for d in sides:
                    near = (
                        f(point + d * mpmath.mpf("1e-12"))
                        if mpmath.isfinite(point)
                        else f(d * mpmath.mpf("1e12") if point > 0 else -mpmath.mpf("1e12"))
                    )
                    conditions[f"|f| large near the point ({'+' if d > 0 else '-'} side)"] = (
                        abs(near) > 1e6
                    )
            else:
                for d in sides if mpmath.isfinite(point) else (1,):
                    est = (
                        mpmath.limit(f, point, direction=d)
                        if mpmath.isfinite(point)
                        else mpmath.limit(f, point)
                    )
                    checks.append(
                        {"name": f"numerical limit ({'+' if d > 0 else '-'} side)",
                         "expected": float(mpmath.re(est)), "actual": computed["decimal"]}
                    )  # fmt: skip
    return {"checks": checks, "conditions": conditions}


def _mp_bound(text: str, mpmath: Any) -> Any:
    t = text.strip().lower()
    if t in ("oo", "inf", "infinity", "+oo", "+inf", "∞", "+∞"):
        return mpmath.inf
    if t in ("-oo", "-inf", "-infinity", "-∞"):
        return -mpmath.inf
    return _mp(parse(text), {}, mpmath)


def _verify_solve(req: dict[str, Any]) -> dict[str, Any]:
    import mpmath
    import sympy as sp

    request, computed = req["request"], req["computed"]
    pairs = [parse_equation(e) for e in request["equations"]]
    checks: list[dict[str, Any]] = []
    conditions: dict[str, bool] = {}
    by_set: dict[int, dict[str, Any]] = {}
    for s in computed["solutions"]:
        by_set.setdefault(s["set"], {})[s["variable"]] = s
    names = set().union(*(variables_of(lhs) | variables_of(rhs) for lhs, rhs in pairs))
    parametric = bool(names - set(computed["unknowns"]))
    with mpmath.workdps(40):
        for k, sol in by_set.items():
            if parametric:
                break
            env = {v: _mp(parse(s["exact"]), {}, mpmath) if "CRootOf" not in s["exact"]
                   else mpmath.mpf(s["decimal"]) for v, s in sol.items()}  # fmt: skip
            for eq, (lhs, rhs) in zip(request["equations"], pairs, strict=True):
                left, right = _mp(lhs, env, mpmath), _mp(rhs, env, mpmath)
                scale = max(1, abs(left), abs(right))
                checks.append(
                    {"name": f"set {k} substituted into {eq}", "expected": 0.0,
                     "actual": float(abs(left - right) / scale)}
                )  # fmt: skip
    # Periodic solutions: substitute n = -1, 0, 1, 2 into each formula.
    general = computed.get("general_solution") or ""
    if computed["infinite"] and general.endswith(" (n integer)") and not parametric:
        (lhs, rhs), (eq,) = pairs[0], request["equations"]
        with mpmath.workdps(40):
            for piece in general.removesuffix(" (n integer)").split("; "):
                var, formula = (t.strip() for t in piece.split("=", 1))
                tree = parse(formula)
                for n in (-1, 0, 1, 2):
                    at = _mp(tree, {"n": mpmath.mpf(n)}, mpmath)
                    left, right = _mp(lhs, {var: at}, mpmath), _mp(rhs, {var: at}, mpmath)
                    checks.append(
                        {"name": f"{piece} with n = {n} substituted into {eq}", "expected": 0.0,
                         "actual": float(abs(left - right) / max(1, abs(left), abs(right)))}
                    )  # fmt: skip
    # Completeness of a polynomial in one unknown: count real roots numerically.
    # Rational equations: roots of the numerator that are not excluded values.
    one = len(computed["unknowns"]) == 1 and len(pairs) == 1
    if computed.get("kind") in ("polynomial", "rational") and one and not parametric:
        lhs, rhs = pairs[0]
        numerator = sp.fraction(sp.together(sp.expand(_sympy(lhs, sp) - _sympy(rhs, sp))))[0]
        poly = sp.Poly(sp.expand(numerator), sp.Symbol(computed["unknowns"][0]))
        roots = [complex(r) for r in poly.nroots(n=30)] if poly.degree() > 0 else []
        with mpmath.workdps(30):
            poles = [float(_mp(parse(e), {}, mpmath)) for e in computed["excluded"]]
        real = sorted(
            r.real
            for r in roots
            if abs(r.imag) < 1e-9 and all(abs(r.real - p) > 1e-9 for p in poles)
        )
        distinct = [r for i, r in enumerate(real) if i == 0 or abs(r - real[i - 1]) > 1e-6]
        checks.append(
            {"name": "real roots counted numerically (nroots)", "expected": float(len(distinct)),
             "actual": float(computed["solution_sets"])}
        )  # fmt: skip
    return {"checks": checks, "conditions": conditions}


_OPERATIONS = {
    "solve": _solve,
    "calculus": _calculus,
    "verify_solve": _verify_solve,
    "verify_calculus": _verify_calculus,
}


def _serve(conn: Connection) -> None:
    """Worker loop: one request at a time, errors returned as text."""
    if sys.platform != "win32":
        import resource

        with contextlib.suppress(ValueError, OSError):  # depends on the host
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    import sympy  # noqa: F401  (imported once, before the first request)

    while True:
        try:
            op, payload = conn.recv()
        except EOFError:
            return
        try:
            conn.send(("ok", _OPERATIONS[op](payload)))
        except ToolError as exc:
            conn.send(("error", str(exc)))
        except (MemoryError, RecursionError):
            conn.send(("error", "The computation needs too much memory"))
        except Exception as exc:  # SymPy raises many types (NotImplementedError, ...)
            conn.send(("error", f"SymPy could not do this: {type(exc).__name__}"))


# --------------------------------------------------------------------------- worker client


class _Worker:
    """One long-lived worker process; killed and restarted when a request is too slow."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process: Any = None
        self._conn: Connection | None = None

    def _start(self) -> Connection:
        if self._process is not None and self._process.is_alive() and self._conn is not None:
            return self._conn
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe()
        self._process = ctx.Process(target=_serve, args=(child,), daemon=True)
        self._process.start()
        child.close()
        self._conn = parent
        return parent

    def _kill(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.join(5)
        self._process, self._conn = None, None

    def run(self, op: str, payload: dict[str, Any], time_limit: float = TIME_LIMIT_S) -> Any:
        with self._lock:
            conn = self._start()
            started = False
            try:
                conn.send((op, payload))
                started = True
                # the first request also waits for the worker to import SymPy
                if not conn.poll(
                    time_limit + 20 if not getattr(self, "_warm", False) else time_limit
                ):
                    self._kill()
                    raise ToolError(f"Computation stopped after {time_limit:g} s")
                status, value = conn.recv()
                self._warm = True
            except (EOFError, BrokenPipeError, OSError) as exc:
                self._kill()
                raise ToolError("The computation was stopped (memory or time limit)") from exc
            finally:
                if not started:
                    self._kill()
        if status == "error":
            raise ToolError(value)
        return value


WORKER = _Worker()


# --------------------------------------------------------------------------- tools

Expression = Annotated[str, Field(min_length=1, max_length=MAX_CHARS)]


class SolveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    equations: list[Expression] = Field(
        min_length=1,
        max_length=MAX_UNKNOWNS,
        description="One or more equations, e.g. ['2x^2 - 3x - 5 = 0'] or ['x + y = 10', "
        "'x - y = 2']. Operators + - * / ^, parentheses, implicit products (2x), "
        "sqrt, root(x, n), sin, cos, tan, exp, ln, log(x, base), abs, pi, e.",
    )
    unknowns: list[Name] | None = Field(
        default=None,
        max_length=MAX_UNKNOWNS,
        description="Letters to solve for; other letters are parameters. Default: all.",
    )


class Root(BaseModel):
    set: int = Field(description="Solution set number (systems can have several).")
    variable: str
    exact: str = Field(description="Exact value, e.g. 5/2 or (3 + sqrt(13))/2.")
    decimal: float | None = Field(description="Decimal value; null when it has parameters.")


class SolveResult(BaseModel):
    equations: list[str]
    unknowns: list[str]
    kind: Literal["polynomial", "rational", "linear_system", "nonlinear_system", "other"]
    degree: int | None
    discriminant: float | None
    solutions: list[Root] = Field(description="Real solutions, sorted.")
    solution_sets: int = Field(description="Number of real solutions (sets for systems).")
    complex_solutions: list[str] = Field(description="Non-real solutions, as text.")
    infinite: bool
    general_solution: str | None
    excluded: list[str] = Field(description="Values that make a denominator zero.")
    exact: bool = Field(description="False when a root has no closed form (CRootOf).")
    steps: list[str]


def solve(params: SolveInput) -> SolveResult:
    for e in params.equations:
        parse_equation(e)  # refuse bad syntax before starting the worker
    out = WORKER.run("solve", params.model_dump())
    return SolveResult(equations=params.equations, **out)


class SolveVerifyInput(BaseModel):
    request: SolveInput
    computed: SolveResult


def _verification(raw: dict[str, Any], method: str, tolerance: Tolerance) -> Verification:
    checks = [check(c["name"], c["expected"], c["actual"], tolerance) for c in raw["checks"]]
    return verification(checks, method, conditions=raw["conditions"])


def verify_solve(params: SolveVerifyInput) -> Verification:
    raw = WORKER.run("verify_solve", params.model_dump(mode="json"))
    return _verification(
        raw,
        "each solution substituted into each equation with 40-digit mpmath arithmetic; "
        "real roots of a polynomial counted again numerically",
        Tolerance(absolute=1e-9),
    )


class DerivativeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["derivative"]
    expression: Expression = Field(description="Function, e.g. x^3 - 2x + sin(x).")
    variable: Name | None = Field(default=None, description="Default: the only letter, or x.")
    order: int = Field(default=1, ge=1, le=5)


class IntegralInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["integral"]
    expression: Expression = Field(description="Integrand, e.g. 3x^2 + 1.")
    variable: Name | None = Field(default=None, description="Default: the only letter, or x.")
    lower: str | None = Field(default=None, max_length=50, description="Lower bound; oo = ∞.")
    upper: str | None = Field(default=None, max_length=50, description="Upper bound; oo = ∞.")


class LimitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["limit"]
    expression: Expression = Field(description="Function, e.g. sin(x)/x.")
    variable: Name | None = Field(default=None, description="Default: the only letter, or x.")
    point: str = Field(max_length=50, description="Point approached, e.g. 0, 2 or oo (∞).")
    direction: Literal["both", "left", "right"] = "both"


CalculusRequest = Annotated[
    DerivativeInput | IntegralInput | LimitInput, Field(discriminator="operation")
]


class CalculusInput(RootModel[CalculusRequest]):
    """One derivative, integral or limit, selected by `operation`."""


class CalculusResult(BaseModel):
    operation: str
    expression: str
    variable: str
    result: str = Field(description="Exact result, e.g. 3*x^2 - 2 or 1/3.")
    decimal: float | None = Field(description="Decimal value when the result is a number.")
    steps: list[str]


def calculus(params: CalculusInput) -> CalculusResult:
    p = params.root
    _no_equals(p.expression)
    out = WORKER.run("calculus", p.model_dump())
    return CalculusResult(operation=p.operation, expression=p.expression, **out)


class CalculusVerifyInput(BaseModel):
    request: CalculusRequest
    computed: CalculusResult


def verify_calculus(params: CalculusVerifyInput) -> Verification:
    raw = WORKER.run("verify_calculus", params.model_dump(mode="json"))
    return _verification(
        raw,
        "numerical differentiation, quadrature or limit extrapolation with mpmath (30 digits)",
        Tolerance(absolute=1e-8, relative=1e-8),
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "symbolic.solve",
        description="Solve equations or systems exactly with SymPy (expressions are parsed "
        "from an allowlist, never evaluated as code), with steps.",
    )(solve)
    registry.tool(
        "symbolic.verify_solve",
        description="Substitute symbolic.solve solutions back into the equations.",
        kind="validated",
    )(verify_solve)
    registry.tool(
        "symbolic.calculus",
        description="Derivative, integral (indefinite or definite) or limit with SymPy, "
        "with steps.",
    )(calculus)
    registry.tool(
        "symbolic.verify_calculus",
        description="Check a symbolic.calculus result numerically with mpmath.",
        kind="validated",
    )(verify_calculus)
