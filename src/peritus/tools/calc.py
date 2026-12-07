"""Exact calculator: evaluates an arithmetic expression so that the model never computes in
its head.

The expression is read by a small parser written here (numbers, + - * / ^, parentheses,
percentages, named variables and five functions). Nothing is passed to Python's `eval`,
`exec` or `ast`: text that is not in this grammar is refused. Arithmetic is exact
(fractions); only `sqrt` and non-integer powers are approximated, and the result says so.
`calc.verify` evaluates the same expression again with 50-digit decimals.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from typing import Annotated, Any

from pydantic import BaseModel, Field

from peritus.errors import ToolError
from peritus.tools.registry import ToolRegistry
from peritus.verify import Tolerance, Verification, check, verification

MAX_CHARS = 500
MAX_TOKENS = 300
MAX_DEPTH = 40
MAX_BITS = 4096  # numerator or denominator size: refuses runaway powers
MAX_EXPONENT = 1000
FUNCTIONS = {"round": (1, 2), "abs": (1, 1), "min": (1, 20), "max": (1, 20), "sqrt": (1, 1)}

_TOKEN = re.compile(
    r"\s*(?:(?P<num>\d{1,3}(?:'\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*)|(?P<op>\*\*|[-+*/^×÷(),%]))"
)
Name = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")]


# --------------------------------------------------------------------------- parser


@dataclass(frozen=True)
class Node:
    kind: str  # "num", "var", "neg", "pct", "bin", "call"
    value: Any = None
    args: tuple[Node, ...] = ()


# Typographic forms copied from requests (run F: "(1'250.40 + 389.75) × 3 − 412.15").
_TYPOGRAPHY = str.maketrans(
    {"\u2212": "-", "\u2013": "-", "\u00b7": "*", "\u22c5": "*", "\u2019": "'",
     "\u00a0": " ", "\u202f": " ", "\u2009": " "}
)  # fmt: skip


# Number notations and words copied from requests (run G: "17,5 % de 800", "2,875.40").
_COMMA_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])")
_DECIMAL_COMMA = re.compile(r"(?<![\d.,])(\d+),(\d+)(?![\d,])")
_PERCENT_OF = re.compile(r"%\s*(?:of|de|du|des|d'|von|vom|di|del|della)\b\s*", re.I)
_CALL = re.compile(r"[A-Za-z_]\w*\s*\(")


def _notation(text: str) -> str:
    """Comma thousands ("2,875.40") and, outside function calls where a comma separates
    arguments, decimal commas ("17,5"); "x % of y" becomes "x % * y"."""
    text = _PERCENT_OF.sub("% * ", text)
    text = _COMMA_THOUSANDS.sub(lambda m: m[0].replace(",", ""), text)
    if not _CALL.search(text):
        text = _DECIMAL_COMMA.sub(r"\1.\2", text)
    return text


def tokenize(text: str) -> list[tuple[str, str]]:
    if len(text) > MAX_CHARS:
        raise ToolError(f"Expression longer than {MAX_CHARS} characters")
    text = _notation(text.translate(_TYPOGRAPHY))
    tokens, pos = [], 0
    text = text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ToolError(f"Unexpected character at position {pos}: {text[pos : pos + 10]!r}")
        kind = m.lastgroup or ""
        value = m[kind]
        tokens.append((kind, {"**": "^", "×": "*", "÷": "/"}.get(value, value)))
        pos = m.end()
    if len(tokens) > MAX_TOKENS:
        raise ToolError(f"Expression has more than {MAX_TOKENS} tokens")
    if not tokens:
        raise ToolError("Empty expression")
    return tokens


class _Parser:
    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.tokens, self.i, self.depth = tokens, 0, 0

    def peek(self) -> str | None:
        return self.tokens[self.i][1] if self.i < len(self.tokens) else None

    def take(self, expected: str | None = None) -> tuple[str, str]:
        if self.i >= len(self.tokens):
            raise ToolError("Expression ends too early")
        tok = self.tokens[self.i]
        if expected is not None and tok[1] != expected:
            raise ToolError(f"Expected '{expected}' but found '{tok[1]}'")
        self.i += 1
        return tok

    def parse(self) -> Node:
        node = self.expr()
        if self.i != len(self.tokens):
            raise ToolError(f"Unexpected '{self.tokens[self.i][1]}'")
        return node

    def expr(self) -> Node:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ToolError("Expression nested too deeply")
        node = self.term()
        while self.peek() in ("+", "-"):
            op = self.take()[1]
            node = Node("bin", op, (node, self.term()))
        self.depth -= 1
        return node

    def term(self) -> Node:
        node = self.unary()
        while self.peek() in ("*", "/"):
            op = self.take()[1]
            node = Node("bin", op, (node, self.unary()))
        return node

    def unary(self) -> Node:
        if self.peek() in ("-", "+"):
            op = self.take()[1]
            self.depth += 1
            if self.depth > MAX_DEPTH:
                raise ToolError("Expression nested too deeply")
            inner = self.unary()
            self.depth -= 1
            return Node("neg", None, (inner,)) if op == "-" else inner
        return self.power()

    def power(self) -> Node:
        base = self.postfix()
        if self.peek() == "^":
            self.take()
            return Node("bin", "^", (base, self.unary()))  # right-associative, -x binds
        return base

    def postfix(self) -> Node:
        node = self.atom()
        while self.peek() == "%":
            self.take()
            node = Node("pct", None, (node,))
        return node

    def atom(self) -> Node:
        kind, value = self.take()
        if kind == "num":
            return Node("num", Fraction(value.replace("'", "")))
        if kind == "name":
            if self.peek() == "(":
                if value not in FUNCTIONS:
                    raise ToolError(f"Unknown function '{value}'")
                self.take("(")
                args = [self.expr()]
                while self.peek() == ",":
                    self.take()
                    args.append(self.expr())
                self.take(")")
                lo, hi = FUNCTIONS[value]
                if not lo <= len(args) <= hi:
                    raise ToolError(f"{value}() takes {lo} to {hi} arguments")
                return Node("call", value, tuple(args))
            return Node("var", value)
        if value == "(":
            node = self.expr()
            self.take(")")
            return node
        raise ToolError(f"Unexpected '{value}'")


def parse(text: str) -> Node:
    return _Parser(tokenize(text)).parse()


# --------------------------------------------------------------------------- evaluation


class _Inexact(Exception):
    pass


def _check_size(x: Fraction) -> Fraction:
    if x.numerator.bit_length() > MAX_BITS or x.denominator.bit_length() > MAX_BITS:
        raise ToolError("Intermediate number too large")
    return x


def _round_half_up(x: Fraction, digits: int) -> Fraction:
    q = Fraction(10) ** digits
    scaled = abs(x) * q
    n = int(scaled + Fraction(1, 2))
    return (n if x >= 0 else -n) / q


def _integer(x: Fraction, what: str) -> int:
    if x.denominator != 1:
        raise ToolError(f"{what} must be a whole number")
    return x.numerator


class _Exact:
    """Evaluates with fractions; records whether an approximation was needed."""

    def __init__(self, variables: dict[str, Fraction]) -> None:
        self.variables, self.exact = variables, True

    def approx(self, x: Decimal) -> Fraction:
        self.exact = False
        return Fraction(x)

    def ev(self, n: Node) -> Fraction:
        if n.kind == "num":
            value: Fraction = n.value
            return value
        if n.kind == "var":
            if n.value not in self.variables:
                raise ToolError(f"Unknown variable '{n.value}'")
            return self.variables[n.value]
        if n.kind == "neg":
            return -self.ev(n.args[0])
        if n.kind == "pct":
            return self.ev(n.args[0]) / 100
        if n.kind == "call":
            args = [self.ev(a) for a in n.args]
            if n.value == "abs":
                return abs(args[0])
            if n.value == "min":
                return min(args)
            if n.value == "max":
                return max(args)
            if n.value == "round":
                digits = _integer(args[1], "round() digits") if len(args) > 1 else 0
                if not 0 <= digits <= 12:
                    raise ToolError("round() digits must be between 0 and 12")
                return _round_half_up(args[0], digits)
            if args[0] < 0:
                raise ToolError("sqrt() of a negative number")
            with localcontext() as ctx:
                ctx.prec = 50
                return self.approx(_dec(args[0]).sqrt())
        a, b = self.ev(n.args[0]), self.ev(n.args[1])
        op = n.value
        if op == "+":
            return _check_size(a + b)
        if op == "-":
            return _check_size(a - b)
        if op == "*":
            return _check_size(a * b)
        if op == "/":
            if b == 0:
                raise ToolError("Division by zero")
            return _check_size(a / b)
        # power
        if b.denominator == 1:
            if abs(b.numerator) > MAX_EXPONENT:
                raise ToolError(f"Exponent larger than {MAX_EXPONENT}")
            if a == 0 and b < 0:
                raise ToolError("Division by zero")
            size = max(a.numerator.bit_length(), a.denominator.bit_length())
            if size * abs(b.numerator) > 2 * MAX_BITS:
                raise ToolError("Intermediate number too large")
            return _check_size(a**b.numerator)
        if a < 0:
            raise ToolError("Non-integer power of a negative number")
        if a == 0:
            return Fraction(0)
        with localcontext() as ctx:
            ctx.prec = 50
            return self.approx((_dec(b) * _dec(a).ln()).exp())


def _dec(x: Fraction) -> Decimal:
    return Decimal(x.numerator) / Decimal(x.denominator)


class _Decimal:
    """Second evaluator: 50-digit decimals, for calc.verify."""

    def __init__(self, variables: dict[str, Decimal]) -> None:
        self.variables = variables

    def ev(self, n: Node) -> Decimal:
        if n.kind == "num":
            return _dec(n.value)
        if n.kind == "var":
            return self.variables[n.value]
        if n.kind == "neg":
            return -self.ev(n.args[0])
        if n.kind == "pct":
            return self.ev(n.args[0]) / 100
        if n.kind == "call":
            args = [self.ev(a) for a in n.args]
            f = n.value
            if f == "abs":
                return abs(args[0])
            if f in ("min", "max"):
                return min(args) if f == "min" else max(args)
            if f == "round":
                q = Decimal(1).scaleb(-int(args[1]) if len(args) > 1 else 0)
                return args[0].quantize(q, rounding=ROUND_HALF_UP)
            return args[0].sqrt()
        a, b = self.ev(n.args[0]), self.ev(n.args[1])
        if n.value == "+":
            return a + b
        if n.value == "-":
            return a - b
        if n.value == "*":
            return a * b
        if n.value == "/":
            return a / b
        if b == b.to_integral_value():
            return a ** int(b)
        return (b * a.ln()).exp()


# --------------------------------------------------------------------------- tools


class CalcInput(BaseModel):
    expression: str = Field(
        min_length=1,
        max_length=MAX_CHARS,
        description="Arithmetic only: numbers (10'000 or 2.5), + - * / ^, parentheses, "
        "x% (= x/100), variables, round(x, digits), abs, min, max, sqrt. "
        "Example: round(10000 * (1 + 2.5%)^10, 2)",
    )
    variables: dict[Name, float] = Field(default_factory=dict, max_length=50)


class CalcResult(BaseModel):
    expression: str
    result: float
    exact: bool = Field(description="False when sqrt or a non-integer power was approximated.")
    fraction: str | None = Field(description="Exact value as p/q when `exact`.")
    decimal: str = Field(description="Value with up to 15 decimals.")


def _variables(params: CalcInput) -> dict[str, Fraction]:
    clash = set(params.variables) & set(FUNCTIONS)
    if clash:
        raise ToolError(f"Variable names clash with functions: {sorted(clash)}")
    return {k: Fraction(str(v)) for k, v in params.variables.items()}


def evaluate(params: CalcInput) -> CalcResult:
    tree = parse(params.expression)
    ev = _Exact(_variables(params))
    value = ev.ev(tree)
    decimal = _round_half_up(value, 15)
    text = f"{_dec(decimal):f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return CalcResult(
        expression=params.expression,
        result=float(value),
        exact=ev.exact,
        fraction=str(value) if ev.exact else None,
        decimal=text,
    )


class VerifyInput(BaseModel):
    request: CalcInput
    computed: CalcResult


def verify(params: VerifyInput) -> Verification:
    tree = parse(params.request.expression)
    with localcontext() as ctx:
        ctx.prec = 50
        variables = {k: _dec(v) for k, v in _variables(params.request).items()}
        expected = _Decimal(variables).ev(tree)
    tolerance = Tolerance(absolute=1e-12, relative=1e-12)
    return verification(
        [check("result", expected, params.computed.result, tolerance)],
        "same expression re-evaluated with 50-digit decimals",
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "calc.evaluate",
        description="Evaluate an arithmetic expression exactly (fractions), with variables, "
        "percentages and round/abs/min/max/sqrt. No code is executed.",
    )(evaluate)
    registry.tool(
        "calc.verify",
        description="Re-evaluate a calc.evaluate expression with 50-digit decimals.",
        kind="validated",
    )(verify)
