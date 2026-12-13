"""Probability: binomial, Poisson and normal distributions, and combinatorics.

SciPy computes the probabilities and quantiles; Python's integers compute the counts.
`prob.verify` recomputes each result another way: binomial sums with exact fractions,
Poisson sums and normal probabilities with mpmath (40 digits), counts with
`math.factorial` products.
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from heipy.errors import ToolError
from heipy.tools.registry import ToolRegistry
from heipy.verify import Check, Tolerance, Verification, check, exact, verification

MAX_N = 10_000
Event = Literal["equal", "at_most", "less_than", "at_least", "more_than", "between"]
_EVENT_TEXT = {
    "equal": "X = {k}", "at_most": "X ≤ {k}", "less_than": "X < {k}",
    "at_least": "X ≥ {k}", "more_than": "X > {k}", "between": "{k} ≤ X ≤ {k2}",
}  # fmt: skip


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BinomialInput(_Op):
    operation: Literal["binomial"]
    n: int = Field(ge=1, le=MAX_N, description="Number of trials.")
    p: float = Field(ge=0, le=1, description="Probability of success in one trial (0 to 1).")
    event: Event = Field(
        description="equal, at_most, less_than, at_least, more_than, between. No success at "
        "all (aucun, kein, nessun, none) is equal with k = 0."
    )
    k: int = Field(ge=0, le=MAX_N, description="Number of successes (lower bound for between).")
    k2: int | None = Field(default=None, ge=0, le=MAX_N, description="Upper bound for between.")


class PoissonInput(_Op):
    operation: Literal["poisson"]
    rate: float = Field(gt=0, le=10_000, description="Mean number of events λ in the interval.")
    event: Event = Field(
        description="equal, at_most, less_than, at_least, more_than, between. No event at all "
        "(aucun, kein, nessun, none) is equal with k = 0."
    )
    k: int = Field(ge=0, le=100_000, description="Number of events (lower bound for between).")
    k2: int | None = Field(default=None, ge=0, le=100_000)


class NormalInput(_Op):
    operation: Literal["normal"]
    mean: float = Field(description="Mean μ.")
    sd: float = Field(gt=0, description="Standard deviation σ.")
    event: Literal["below", "above", "between", "quantile"] = Field(
        description="P(X < x), P(X > x), P(a < X < b), or the x with P(X < x) = probability."
    )
    x: float | None = Field(default=None, description="Value x (lower bound for between).")
    x2: float | None = Field(default=None, description="Upper bound for between.")
    probability: float | None = Field(default=None, gt=0, lt=1, description="For quantile.")


class _SamplingInput(_Op):
    df: float = Field(gt=0, le=1_000_000, description="Degrees of freedom.")
    event: Literal["below", "above", "between", "two_sided", "quantile"] = Field(
        description="P(X < x), P(X > x), P(x < X < x2), P(|T| > |x|) (Student t only), "
        "or the x with P(X < x) = probability."
    )
    x: float | None = Field(default=None, description="Value x (lower bound for between).")
    x2: float | None = Field(default=None, description="Upper bound for between.")
    probability: float | None = Field(default=None, gt=0, lt=1, description="For quantile.")


class StudentInput(_SamplingInput):
    operation: Literal["student_t"]


class ChiSquareInput(_SamplingInput):
    operation: Literal["chi_square"]


SamplingInput = StudentInput | ChiSquareInput


class CombinatoricsInput(_Op):
    operation: Literal["combinatorics"]
    kind: Literal[
        "factorial", "combinations", "permutations", "combinations_with_repetition",
        "arrangements_with_repetition",
    ] = Field(description="n!, C(n,k), P(n,k), C(n+k-1,k) or n^k.")  # fmt: skip
    n: int = Field(ge=0, le=1000)
    k: int | None = Field(default=None, ge=0, le=1000)


ProbRequest = Annotated[
    BinomialInput | PoissonInput | NormalInput | StudentInput | ChiSquareInput | CombinatoricsInput,
    Field(discriminator="operation"),
]


class ProbInput(RootModel[ProbRequest]):
    """One probability or counting question, selected by `operation`."""


class ProbResult(BaseModel):
    operation: str
    event: str = Field(description="The event, e.g. X ≤ 3.")
    probability: float | None = Field(default=None, description="Between 0 and 1.")
    percent: float | None = Field(default=None, description="The probability in percent.")
    quantile: float | None = Field(default=None, description="x for a normal quantile.")
    z: float | None = Field(default=None, description="Standardised value(s), (x - μ) / σ.")
    z2: float | None = None
    count: float | None = Field(default=None, description="Combinatorics: the number.")
    exact: str | None = Field(default=None, description="Combinatorics: all the digits.")
    expected: float | None = Field(default=None, description="Mean of the distribution.")
    std_dev: float | None = Field(default=None, description="Standard deviation.")
    formula: str
    steps: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _range(event: str, k: int, k2: int | None, top: int | None) -> tuple[int, int | None]:
    """Inclusive [low, high] of the event; high None = no upper bound."""
    if event == "equal":
        return k, k
    if event == "at_most":
        return 0, k
    if event == "less_than":
        if k == 0:
            raise ToolError("P(X < 0) is 0: give a positive bound")
        return 0, k - 1
    if event == "at_least":
        return k, top
    if event == "more_than":
        return k + 1, top
    if k2 is None or k2 < k:
        raise ToolError("For between, give k and an upper bound k2 ≥ k")
    return k, k2


def _discrete(p: BinomialInput | PoissonInput) -> ProbResult:
    from scipy import stats

    dist: Any
    if isinstance(p, BinomialInput):
        dist = stats.binom(p.n, p.p)
        top: int | None = p.n
        if p.k > p.n or (p.k2 or 0) > p.n:
            raise ToolError(f"k cannot be more than n = {p.n}")
        formula = "P(X = k) = C(n, k) p^k (1 - p)^(n - k)"
        mean, sd = p.n * p.p, math.sqrt(p.n * p.p * (1 - p.p))
        params = f"n = {p.n}, p = {p.p:g}"
    else:
        dist = stats.poisson(p.rate)
        top = None
        formula = "P(X = k) = e^(-λ) λ^k / k!"
        mean, sd = p.rate, math.sqrt(p.rate)
        params = f"λ = {p.rate:g}"
    low, high = _range(p.event, p.k, p.k2, top)
    if high is None:
        prob = float(dist.sf(low - 1))
    elif low > high:
        prob = 0.0
    else:
        prob = float(dist.cdf(high) - (dist.cdf(low - 1) if low > 0 else 0.0))
        if high == low:
            prob = float(dist.pmf(low))
    prob = min(max(prob, 0.0), 1.0)
    event = _EVENT_TEXT[p.event].format(k=p.k, k2=p.k2)
    bounds = f"sum of P(X = j) for j = {low} to {high if high is not None else '∞'}"
    if p.event in ("at_least", "more_than"):
        bounds = f"1 - P(X ≤ {low - 1})"
    return ProbResult(
        operation=p.operation, event=event, probability=prob, percent=prob * 100,
        expected=mean, std_dev=sd, formula=formula,
        steps=[f"{p.operation.capitalize()} with {params}", f"P({event}) = {bounds}",
               f"P({event}) = {prob:.6g}"],
    )  # fmt: skip


def _normal(p: NormalInput) -> ProbResult:
    from scipy import stats

    dist = stats.norm(p.mean, p.sd)
    if p.event == "quantile":
        if p.probability is None:
            raise ToolError("Give the probability for a quantile")
        x = float(dist.ppf(p.probability))
        z = (x - p.mean) / p.sd
        return ProbResult(
            operation="normal", event=f"P(X < x) = {p.probability:g}", quantile=x, z=z,
            probability=p.probability, percent=p.probability * 100,
            expected=p.mean, std_dev=p.sd, formula="x = μ + z σ",
            steps=[f"z with Φ(z) = {p.probability:g}: z = {z:.6g}",
                   f"x = {p.mean:g} + {z:.6g} x {p.sd:g} = {x:.6g}"],
        )  # fmt: skip
    if p.x is None:
        raise ToolError("Give the value x")
    z = (p.x - p.mean) / p.sd
    z2 = None
    if p.event == "below":
        prob, event = float(dist.cdf(p.x)), f"X < {p.x:g}"
    elif p.event == "above":
        prob, event = float(dist.sf(p.x)), f"X > {p.x:g}"
    else:
        if p.x2 is None or p.x2 < p.x:
            raise ToolError("For between, give x and an upper bound x2 ≥ x")
        z2 = (p.x2 - p.mean) / p.sd
        prob, event = float(dist.cdf(p.x2) - dist.cdf(p.x)), f"{p.x:g} < X < {p.x2:g}"
    steps = [f"z = (x - μ) / σ = ({p.x:g} - {p.mean:g}) / {p.sd:g} = {z:.6g}"]
    if z2 is not None:
        steps.append(f"z2 = ({p.x2:g} - {p.mean:g}) / {p.sd:g} = {z2:.6g}")
    steps.append(f"P({event}) = {prob:.6g}")
    return ProbResult(
        operation="normal", event=event, probability=prob, percent=prob * 100, z=z, z2=z2,
        expected=p.mean, std_dev=p.sd, formula="z = (x - μ) / σ; P from the standard normal Φ",
        steps=steps,
        notes=["For a continuous variable, P(X < x) and P(X ≤ x) are the same."],
    )  # fmt: skip


def _sampling(p: SamplingInput) -> ProbResult:
    from scipy import stats

    t = p.operation == "student_t"
    dist = stats.t(p.df) if t else stats.chi2(p.df)
    name = f"Student t ({p.df:g} df)" if t else f"chi-square ({p.df:g} df)"
    formula = f"{name} distribution"
    if p.event == "quantile":
        if p.probability is None:
            raise ToolError("Give the probability for a quantile")
        x = float(dist.ppf(p.probability))
        notes = ["Two-sided critical value at level α: use probability 1 - α/2."] if t else []
        return ProbResult(
            operation=p.operation, event=f"P(X < x) = {p.probability:g}", quantile=x,
            probability=p.probability, percent=p.probability * 100, formula=formula,
            steps=[f"x with P(X < x) = {p.probability:g} for {name}: x = {x:.6g}"], notes=notes,
        )  # fmt: skip
    if p.x is None:
        raise ToolError("Give the value x")
    if p.event == "two_sided" and not t:
        raise ToolError("Two-sided probabilities are for the Student t distribution")
    if not t and p.x < 0:
        raise ToolError("A chi-square value is not negative")
    if p.event == "below":
        prob, event = float(dist.cdf(p.x)), f"X < {p.x:g}"
    elif p.event == "above":
        prob, event = float(dist.sf(p.x)), f"X > {p.x:g}"
    elif p.event == "two_sided":
        prob, event = float(2 * dist.sf(abs(p.x))), f"|T| > {abs(p.x):g}"
    else:
        if p.x2 is None or p.x2 < p.x:
            raise ToolError("For between, give x and an upper bound x2 ≥ x")
        prob, event = float(dist.cdf(p.x2) - dist.cdf(p.x)), f"{p.x:g} < X < {p.x2:g}"
    return ProbResult(
        operation=p.operation, event=event, probability=prob, percent=prob * 100,
        expected=float(dist.mean()) if p.df > (1 if t else 0) else None,
        formula=formula, steps=[f"P({event}) for {name} = {prob:.6g}"],
    )  # fmt: skip


def count(kind: str, n: int, k: int | None) -> int:
    if kind == "factorial":
        return math.factorial(n)
    if k is None:
        raise ToolError("Give k")
    if kind == "combinations":
        return math.comb(n, k)
    if kind == "permutations":
        return math.perm(n, k)
    if kind == "combinations_with_repetition":
        if n == 0:
            raise ToolError("n must be at least 1")
        return math.comb(n + k - 1, k)
    return int(n**k)


_COUNT_FORMULA = {
    "factorial": "n! = 1 x 2 x ... x n", "combinations": "C(n, k) = n! / (k! (n - k)!)",
    "permutations": "P(n, k) = n! / (n - k)!",
    "combinations_with_repetition": "C(n + k - 1, k)", "arrangements_with_repetition": "n^k",
}  # fmt: skip


def _combinatorics(p: CombinatoricsInput) -> ProbResult:
    if p.kind in ("combinations", "permutations") and (p.k or 0) > p.n:
        raise ToolError("k cannot be more than n without repetition")
    c = count(p.kind, p.n, p.k)
    if c.bit_length() > 1000:
        raise ToolError("The number has more than 300 digits")
    event = f"n = {p.n}" + (f", k = {p.k}" if p.k is not None and p.kind != "factorial" else "")
    return ProbResult(
        operation="combinatorics", event=event, count=float(c), exact=str(c),
        formula=_COUNT_FORMULA[p.kind], steps=[f"{_COUNT_FORMULA[p.kind]} with {event} = {c}"],
    )  # fmt: skip


def compute(params: ProbInput) -> ProbResult:
    p = params.root
    if isinstance(p, BinomialInput | PoissonInput):
        return _discrete(p)
    if isinstance(p, NormalInput):
        return _normal(p)
    if isinstance(p, StudentInput | ChiSquareInput):
        return _sampling(p)
    return _combinatorics(p)


class VerifyInput(BaseModel):
    request: ProbRequest
    computed: ProbResult


def verify(params: VerifyInput) -> Verification:
    import mpmath

    mpmath.mp.dps = 40
    p, r = params.request, params.computed
    checks: list[Check] = []
    tol = Tolerance(absolute=1e-12, relative=1e-9)
    if isinstance(p, BinomialInput):
        low, high = _range(p.event, p.k, p.k2, p.n)
        q = exact(p.p)
        top = p.n if high is None else high
        total = sum(
            (
                Fraction(math.comb(p.n, j)) * q**j * (1 - q) ** (p.n - j)
                for j in range(low, top + 1)
            ),
            Fraction(0),
        )
        checks.append(check("exact sum with fractions", total, r.probability or 0, tol))
    elif isinstance(p, PoissonInput):
        low, high = _range(p.event, p.k, p.k2, None)
        lam = mpmath.mpf(str(p.rate))

        def pmf(j: int) -> Any:
            return mpmath.exp(-lam) * lam**j / mpmath.factorial(j)

        if high is None:
            value = 1 - mpmath.fsum(pmf(j) for j in range(0, low))
        else:
            value = mpmath.fsum(pmf(j) for j in range(low, high + 1))
        checks.append(check("Poisson sum (mpmath)", float(value), r.probability or 0, tol))
    elif isinstance(p, StudentInput | ChiSquareInput):
        df = mpmath.mpf(str(p.df))

        def cdf(x: float) -> Any:
            v = mpmath.mpf(str(x))
            if p.operation == "chi_square":
                return mpmath.gammainc(df / 2, 0, v / 2, regularized=True)
            tail = mpmath.betainc(df / 2, mpmath.mpf(1) / 2, 0, df / (df + v**2), regularized=True)
            return 1 - tail / 2 if v >= 0 else tail / 2

        if p.event == "quantile":
            checks.append(check("CDF(quantile) = probability", float(cdf(r.quantile or 0)),
                                p.probability or 0, Tolerance(absolute=1e-9)))  # fmt: skip
        else:
            x = p.x or 0
            if p.event == "below":
                value = cdf(x)
            elif p.event == "above":
                value = 1 - cdf(x)
            elif p.event == "two_sided":
                value = 2 * (1 - cdf(abs(x)))
            else:
                value = cdf(p.x2 or 0) - cdf(x)
            checks.append(check("CDF from the incomplete beta or gamma function (mpmath)",
                                float(value), r.probability or 0,
                                Tolerance(absolute=1e-12, relative=1e-9)))  # fmt: skip
    elif isinstance(p, NormalInput):

        def phi(x: float) -> Any:
            return mpmath.ncdf(
                mpmath.mpf(str(x)), mu=mpmath.mpf(str(p.mean)), sigma=mpmath.mpf(str(p.sd))
            )

        if p.event == "quantile":
            checks.append(check("Φ(quantile) = probability", float(phi(r.quantile or 0)),
                                p.probability or 0, Tolerance(absolute=1e-9)))  # fmt: skip
        else:
            if p.event == "below":
                value = phi(p.x or 0)
            elif p.event == "above":
                value = 1 - phi(p.x or 0)
            else:
                value = phi(p.x2 or 0) - phi(p.x or 0)
            checks.append(check("normal CDF (mpmath)", float(value), r.probability or 0,
                                Tolerance(absolute=1e-12, relative=1e-9)))  # fmt: skip
    else:
        n, k = p.n, p.k or 0
        if p.kind == "factorial":
            again = math.prod(range(1, n + 1))
        elif p.kind == "combinations":
            again = math.prod(range(n - k + 1, n + 1)) // math.prod(range(1, k + 1))
        elif p.kind == "permutations":
            again = math.prod(range(n - k + 1, n + 1))
        elif p.kind == "combinations_with_repetition":
            again = math.prod(range(n, n + k)) // math.prod(range(1, k + 1))
        else:
            again = math.prod([n] * k)
        return verification(
            [], "count again with products of integers",
            conditions={"same integer": str(again) == r.exact},
        )  # fmt: skip
    return verification(
        checks,
        "binomial sums with exact fractions; Poisson, normal, Student t and chi-square with "
        "mpmath (40 digits)",
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "prob.compute",
        description="Binomial, Poisson and normal probabilities and quantiles, and "
        "combinatorics (factorial, combinations, permutations).",
    )(compute)
    registry.tool(
        "prob.verify",
        description="Recompute a prob.compute result with exact fractions or mpmath.",
        kind="validated",
    )(verify)
