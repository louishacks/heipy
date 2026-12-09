"""Ordinary differential equations with SymPy `dsolve`, behind the parser of `symbolic`.

The model writes the equation as text ("y'' + 3y' + 2y = 0", "dy/dt = -0.5y") and the
initial conditions as "y(0) = 1", "y'(0) = 0". Derivatives are rewritten to reserved
names (y' -> y_1) before the text reaches the `symbolic` parser, so SymPy never reads
text. `dsolve` runs in a worker process killed after `TIME_LIMIT_S` seconds.

The check does not use SymPy: each solution is read back by the parser, differentiated
numerically with mpmath and put into the equation at several points; the initial
conditions are checked the same way. Arbitrary constants (C1, C2) get fixed test values.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from peritus.errors import ToolError
from peritus.sandbox import Worker
from peritus.tools.registry import ToolRegistry
from peritus.tools.symbolic import (
    _TYPOGRAPHY,
    MAX_CHARS,
    MEMORY_LIMIT,
    TIME_LIMIT_S,
    Name,
    Node,
    _float,
    _mp,
    _no_equals,
    _sympy,
    _text,
    parse,
    parse_equation,
    variables_of,
)
from peritus.verify import Tolerance, Verification, check, verification

MAX_ORDER = 3
MAX_SOLUTIONS = 4
MAX_METHODS = 4  # methods tried, within the worker's time limit
# Test values for the arbitrary constants of a general solution.
TEST_CONSTANTS = ("0.7", "-1.3", "0.4", "1.1")
_LETTER = re.compile(r"^[A-Za-z]$")
# SymPy method names, in the order a course would use them.
PREFERRED = (
    "nth_linear_constant_coeff",
    "separable",
    "1st_linear",
    "Bernoulli",
    "1st_exact",
    "nth_linear_euler",
)


def _derivative_name(fn: str, k: int) -> str:
    return fn if k == 0 else f"{fn}_{k}"


def rewrite(text: str, fn: str, var: str) -> str:
    """y'', d2y/dx2, dy/dx, y(x) and y'(x) to the reserved names y_2, y_1 and y."""
    if not (_LETTER.match(fn) and _LETTER.match(var)) or fn == var:
        raise ToolError("The function and the variable are two different letters (y and x)")
    t = text.translate(_TYPOGRAPHY)
    if re.search(rf"(?<![A-Za-z_]){fn}_\d", t):
        raise ToolError(f"{fn}_1, {fn}_2... are reserved: write derivatives as {fn}' or {fn}''")
    f, v = re.escape(fn), re.escape(var)
    t = re.sub(rf"d\s*(?:\^\s*)?(?:2|²)\s*{f}\s*/\s*d\s*{v}\s*(?:\^\s*)?(?:2|²)", f"{fn}''", t)
    t = re.sub(rf"d\s*{f}\s*/\s*d\s*{v}", f"{fn}'", t)
    t = re.sub(rf"(?<![A-Za-z_]){f}('*)\s*\(\s*{v}\s*\)", rf"{fn}\1", t)
    t = re.sub(rf"(?<![A-Za-z_]){f}('{{1,{MAX_ORDER}}})(?!')", lambda m: f"{fn}_{len(m[1])}", t)
    if "'" in t:
        raise ToolError(f"Write derivatives as {fn}', {fn}'' or d{fn}/d{var} (order 1 to 3)")
    return t


def read_equation(text: str, fn: str, var: str) -> tuple[Node, Node, int]:
    lhs, rhs = parse_equation(rewrite(text, fn, var))
    names = variables_of(lhs) | variables_of(rhs)
    allowed = {var} | {_derivative_name(fn, k) for k in range(MAX_ORDER + 1)}
    if extra := sorted(names - allowed):
        raise ToolError(
            f"Unknown letter(s) {', '.join(extra)}: give every parameter as a number "
            f"(the function is {fn}, the variable {var})"
        )
    order = max((k for k in range(1, MAX_ORDER + 1) if _derivative_name(fn, k) in names), default=0)
    if order == 0:
        raise ToolError(f"No derivative of {fn} in the equation: write {fn}' or d{fn}/d{var}")
    return lhs, rhs, order


def read_condition(text: str, fn: str, order: int) -> tuple[int, Node, Node]:
    """`y(0) = 1` or `y'(0) = 0`: (derivative order, point, value), both numbers."""
    m = re.match(
        rf"^\s*{re.escape(fn)}('*)\s*\(\s*([^()=]+?)\s*\)\s*=\s*(.+?)\s*$",
        text.translate(_TYPOGRAPHY),
    )
    if not m:
        raise ToolError(f"Write each initial condition as {fn}(0) = 1 or {fn}'(0) = 0")
    k = len(m[1])
    if k >= order:
        raise ToolError(f"A condition on {fn}{m[1]} does not fit an equation of order {order}")
    point, value = _no_equals(m[2]), _no_equals(m[3])
    if variables_of(point) or variables_of(value):
        raise ToolError("Initial conditions use numbers only")
    return k, point, value


# --------------------------------------------------------------------------- worker


def _characteristic(sp: Any, expr: Any, ys: list[Any]) -> list[str]:
    """Steps for a linear equation with constant coefficients: r^n + ... = 0 and its roots."""
    try:
        poly = sp.Poly(expr, *ys)
    except sp.PolynomialError:
        return []
    if poly.total_degree() != 1:
        return []
    coeffs = [poly.coeff_monomial(y) for y in ys]
    if not all(c.is_number for c in coeffs):
        return []
    r = sp.Symbol("r")
    char = sum((c * r**k for k, c in enumerate(coeffs)), sp.Integer(0))
    roots = sp.roots(sp.Poly(char, r))
    listed = ", ".join(
        f"{_text(root)}" + (f" (x{m})" if m > 1 else "") for root, m in roots.items()
    )
    steps = [f"Characteristic equation: {_text(sp.expand(char))} = 0, roots {listed}"]
    forcing = expr.subs({y: 0 for y in ys})
    if forcing != 0:
        steps.append(f"Right-hand side {_text(-forcing)}: particular solution added")
    return steps


def _solve(req: dict[str, Any]) -> dict[str, Any]:
    import sympy as sp

    fn, var = req["function"], req["variable"]
    lhs, rhs, order = read_equation(req["equation"], fn, var)
    x = sp.Symbol(var)
    f = sp.Function(fn)(x)
    ys = [sp.Symbol(_derivative_name(fn, k)) for k in range(order + 1)]
    raw = _sympy(lhs, sp) - _sympy(rhs, sp)
    eq = sp.Eq(raw.subs({ys[k]: f.diff(x, k) for k in range(order + 1)}), 0)
    ics: dict[Any, Any] = {}
    for text in req.get("conditions") or []:
        k, point, value = read_condition(text, fn, order)
        x0 = _sympy(point, sp)
        ics[f.subs(x, x0) if k == 0 else f.diff(x, k).subs(x, x0)] = _sympy(value, sp)
    if len(ics) > order:
        raise ToolError(f"An equation of order {order} takes at most {order} conditions")
    hints = sp.classify_ode(eq, f)
    if not hints:
        raise ToolError("SymPy does not know a method for this equation")
    # the method taught in class first, when SymPy lists it; then SymPy's own order
    ordered = [h for p in PREFERRED for h in hints if h.startswith(p)]
    ordered += [h for h in hints if h not in ordered]
    candidates = [h for h in ordered if not h.endswith("_Integral")][:MAX_METHODS]
    failure = "SymPy found only an implicit solution"
    for hint in candidates:
        try:
            general_list = _explicit(sp, sp.dsolve(eq, f, hint=hint), f)
            found_list = _explicit(sp, sp.dsolve(eq, f, hint=hint, ics=ics), f) if ics else None
        except ToolError as exc:
            failure = str(exc)
            continue
        except (ValueError, NotImplementedError) as exc:
            failure = f"The initial conditions cannot be applied: {exc}" if ics else str(exc)
            continue
        break
    else:
        raise ToolError(failure)
    steps = [f"Order {order}; method: {hint.replace('_', ' ')}"]
    if order > 1:
        steps += _characteristic(sp, sp.expand(raw), ys)
    general = [_text(e) for e in general_list]
    if found_list is not None:
        steps.append("General solution: " + "; ".join(f"{fn} = {g}" for g in general))
    expressions = found_list if found_list is not None else general_list
    constants = sorted(
        {str(c) for e in expressions for c in e.free_symbols if re.fullmatch(r"C\d+", str(c))}
    )
    y_at = None
    if req.get("at") is not None and not constants and len(expressions) == 1:
        y_at = _float(expressions[0].subs(x, _sympy(_no_equals(str(req["at"])), sp)))
    return {
        "order": order,
        "method": hint,
        "solutions": [f"{fn} = {_text(e)}" for e in expressions],
        "expressions": [_text(e) for e in expressions],
        "constants": constants,
        "y_at": y_at,
        "steps": steps,
    }


def _explicit(sp: Any, found: Any, f: Any) -> list[Any]:
    """The right-hand sides of dsolve's answer, when all are explicit and real."""
    found_list = found if isinstance(found, list) else [found]
    if len(found_list) > MAX_SOLUTIONS:
        raise ToolError(f"More than {MAX_SOLUTIONS} solutions")
    for s in found_list:
        if s.lhs != f:
            raise ToolError("SymPy found only an implicit solution")
        if s.rhs.has(sp.Integral) or s.rhs.has(sp.I):
            raise ToolError("No closed form in real functions for this equation")
    return [s.rhs for s in found_list]


def _verify(req: dict[str, Any]) -> dict[str, Any]:
    import mpmath

    request, computed = req["request"], req["computed"]
    fn, var = request["function"], request["variable"]
    lhs, rhs, order = read_equation(request["equation"], fn, var)
    conditions = [read_condition(c, fn, order) for c in request.get("conditions") or []]
    consts = {c: mpmath.mpf(v) for c, v in zip(computed["constants"], TEST_CONSTANTS, strict=False)}
    checks: list[dict[str, Any]] = []
    flags: dict[str, bool] = {"one expression per solution": True}
    if len(computed["expressions"]) != len(computed["solutions"]):
        flags["one expression per solution"] = False
    with mpmath.workdps(30):
        for i, text in enumerate(computed["expressions"], 1):
            tree = parse(text)

            def y(t: Any, tree: Node = tree) -> Any:
                return _mp(tree, {var: t, **consts}, mpmath)

            points = []
            for p in ("0.37", "1.29", "0.81", "2.13", "-0.6", "3.3"):
                t = mpmath.mpf(p)
                try:
                    values = [mpmath.diff(y, t, k) for k in range(order + 1)]
                except (ZeroDivisionError, ValueError, ToolError):
                    continue
                if all(mpmath.isfinite(v) and mpmath.im(v) == 0 for v in values):
                    points.append((t, values))
                if len(points) == 3:
                    break
            flags[f"solution {i} defined at sample points"] = bool(points)
            for t, values in points:
                env = {var: t, **{_derivative_name(fn, k): v for k, v in enumerate(values)}}
                left, right = _mp(lhs, env, mpmath), _mp(rhs, env, mpmath)
                checks.append(
                    {"name": f"solution {i}: equation at {var} = {mpmath.nstr(t, 3)}",
                     "expected": float(mpmath.re(left)), "actual": float(mpmath.re(right))}
                )  # fmt: skip
            for k, point, value in conditions:
                x0 = _mp(point, {}, mpmath)
                checks.append(
                    {"name": f"solution {i}: {fn}{chr(39) * k}({mpmath.nstr(x0, 6)})",
                     "expected": float(_mp(value, {}, mpmath)),
                     "actual": float(mpmath.re(mpmath.diff(y, x0, k)))}
                )  # fmt: skip
            if computed.get("y_at") is not None and request.get("at") is not None:
                at = _mp(parse(str(request["at"])), {}, mpmath)
                checks.append(
                    {"name": f"{fn}({mpmath.nstr(at, 6)})", "expected": float(y(at)),
                     "actual": computed["y_at"]}
                )  # fmt: skip
    return {"checks": checks, "conditions": flags}


OPERATIONS = {"solve": _solve, "verify": _verify}

WORKER = Worker(
    "peritus.tools.ode", time_limit=TIME_LIMIT_S, memory_limit=MEMORY_LIMIT, warm=("sympy",)
)


# --------------------------------------------------------------------------- tools

Text = Annotated[str, Field(min_length=1, max_length=MAX_CHARS)]


class OdeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    equation: Text = Field(
        description="The equation, e.g. y'' + 3y' + 2y = 0 or dy/dt = -0.5y. Derivatives "
        "y', y'', y''' or dy/dx; every parameter as a number."
    )
    function: Name = Field(default="y", description="Letter of the unknown function.")
    variable: Name = Field(default="x", description="Letter of the variable, e.g. x or t.")
    conditions: list[Annotated[str, Field(max_length=80)]] = Field(
        default_factory=list,
        max_length=MAX_ORDER,
        description="Initial conditions, e.g. ['y(0) = 1', \"y'(0) = 0\"].",
    )
    at: str | None = Field(
        default=None, max_length=30, description="Value of the variable where y is wanted."
    )


class OdeResult(BaseModel):
    equation: str
    order: int
    method: str = Field(description="SymPy's classification, e.g. separable or 1st_linear.")
    solutions: list[str] = Field(description="e.g. y = C1*exp(-x) + C2*exp(-2*x).")
    expressions: list[str] = Field(description="Right-hand sides of the solutions.")
    constants: list[str] = Field(description="Arbitrary constants left (C1, C2).")
    y_at: float | None = Field(description="The solution at `at`, when it has no constant.")
    steps: list[str]


def solve(params: OdeInput) -> OdeResult:
    order = read_equation(params.equation, params.function, params.variable)[2]
    for c in params.conditions:
        read_condition(c, params.function, order)  # refuse bad syntax before the worker
    if params.at is not None and variables_of(_no_equals(params.at)):
        raise ToolError("`at` is a number")
    out = WORKER.run("solve", params.model_dump())
    return OdeResult(equation=params.equation, **out)


class OdeVerifyInput(BaseModel):
    request: OdeInput
    computed: OdeResult


def verify(params: OdeVerifyInput) -> Verification:
    raw = WORKER.run("verify", params.model_dump(mode="json"))
    checks = [
        check(c["name"], c["expected"], c["actual"], Tolerance(absolute=1e-8, relative=1e-8))
        for c in raw["checks"]
    ]
    return verification(
        checks,
        "each solution read back by the parser, differentiated numerically with mpmath "
        "(30 digits) and put into the equation and the initial conditions; constants C1, C2 "
        "set to test values",
        conditions=raw["conditions"],
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "ode.solve",
        description="Solve an ordinary differential equation (order 1 to 3) with SymPy "
        "dsolve, with initial conditions; the text is parsed from an allowlist.",
    )(solve)
    registry.tool(
        "ode.verify",
        description="Put ode.solve solutions back into the equation numerically (mpmath).",
        kind="validated",
    )(verify)
