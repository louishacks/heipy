"""Deterministic statistics: descriptive statistics, correlation, linear regression and
comparison of two means.

`analyze` computes with SciPy. `verify` recomputes the headline statistic with plain NumPy
so a workflow can check numerical consistency. Interpretations and caveats are fixed
rules, not model output: the model only explains them.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator
from scipy import stats

from peritus.errors import ToolError
from peritus.result import ValueKind
from peritus.tools.registry import ToolRegistry
from peritus.units import RATIO

MAX_POINTS = 100_000
Number = Annotated[float, Field(allow_inf_nan=False)]
Values = Annotated[list[Number], Field(min_length=1, max_length=MAX_POINTS)]
Sample = Annotated[list[Number], Field(min_length=2, max_length=MAX_POINTS)]

ALPHA = 0.05
CORRELATION_NOT_CAUSATION = "Correlation does not imply causation."


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Paired(_Input):
    x: Values
    y: Values
    x_label: str = "x"
    y_label: str = "y"

    @model_validator(mode="after")
    def _same_length(self) -> _Paired:
        if len(self.x) != len(self.y):
            raise ValueError(f"x and y must have the same length ({len(self.x)} != {len(self.y)})")
        if len(self.x) < 3:
            raise ValueError("at least 3 pairs are needed")
        return self


class DescribeInput(_Input):
    operation: Literal["describe"]
    values: Values
    label: str = "values"


class CorrelationInput(_Paired):
    operation: Literal["correlation"]
    method: Literal["pearson", "spearman"] = "pearson"


class RegressionInput(_Paired):
    operation: Literal["regression"]


class CompareMeansInput(_Input):
    operation: Literal["compare_means"]
    a: Sample
    b: Sample
    a_label: str = "a"
    b_label: str = "b"


StatsRequest = Annotated[
    DescribeInput | CorrelationInput | RegressionInput | CompareMeansInput,
    Field(discriminator="operation"),
]


class AnalyzeInput(RootModel[StatsRequest]):
    """One statistical analysis, selected by `operation`."""


class StatsResult(BaseModel):
    operation: str
    n: int
    statistics: dict[str, float | None]
    headline: str = Field(description="Name of the headline statistic in `statistics`.")
    method: str
    interpretation: list[str]
    caveats: list[str]


class VerifyInput(BaseModel):
    request: StatsRequest
    computed: StatsResult


class Verification(BaseModel):
    consistent: bool
    statistic: str
    expected: float | None
    actual: float | None
    abs_difference: float | None
    tolerance: float
    method: str


# --------------------------------------------------------------------------- helpers


def _r(x: float | None, digits: int = 10) -> float | None:
    if x is None or not math.isfinite(x):
        return None
    return round(float(x), digits)


def _strength(r: float) -> str:
    a = abs(r)
    if a < 0.1:
        return "negligible"
    if a < 0.3:
        return "weak"
    if a < 0.5:
        return "moderate"
    if a < 0.7:
        return "strong"
    return "very strong"


def _significance(p: float | None) -> str:
    if p is None:
        return "The p-value could not be computed."
    verdict = "statistically significant" if p < ALPHA else "not statistically significant"
    shown = "p < 0.0001" if p < 1e-4 else f"p = {p:.4g}"
    return f"The result is {verdict} at the 5 % level ({shown})."


def _sample_caveats(n: int) -> list[str]:
    if n < 30:
        return [f"Small sample (n = {n}): estimates and p-values are uncertain."]
    return []


def _constant(values: list[float]) -> bool:
    return max(values) == min(values)


# --------------------------------------------------------------------------- analyses


def _describe(p: DescribeInput) -> StatsResult:
    v = np.asarray(p.values, dtype=float)
    n = len(v)
    q1, median, q3 = np.percentile(v, [25, 50, 75])
    std = float(np.std(v, ddof=1)) if n > 1 else None
    return StatsResult(
        operation="describe",
        n=n,
        statistics={
            "mean": _r(v.mean()),
            "median": _r(median),
            "std": _r(std),
            "min": _r(v.min()),
            "q1": _r(q1),
            "q3": _r(q3),
            "max": _r(v.max()),
            "sum": _r(float(v.sum())),
        },
        headline="mean",
        method="Sample statistics; standard deviation with n - 1; quartiles by linear interpolation.",
        interpretation=[f"{p.label}: {n} values from {_r(v.min())} to {_r(v.max())}."],
        caveats=_sample_caveats(n) if n > 1 else ["A single value has no spread."],
    )


def _correlation(p: CorrelationInput) -> StatsResult:
    n = len(p.x)
    caveats = [CORRELATION_NOT_CAUSATION, *_sample_caveats(n)]
    if _constant(p.x) or _constant(p.y):
        return StatsResult(
            operation="correlation",
            n=n,
            statistics={"r": None, "p_value": None},
            headline="r",
            method=f"{p.method.title()} correlation",
            interpretation=["The correlation is undefined because one variable is constant."],
            caveats=caveats,
        )
    res: Any
    if p.method == "pearson":
        res = stats.pearsonr(p.x, p.y)
        caveats.append("Pearson's r measures linear association only and is sensitive to outliers.")
    else:
        res = stats.spearmanr(p.x, p.y)
        caveats.append("Spearman's rho measures monotonic association between ranks.")
    r, pv = float(res.statistic), float(res.pvalue)
    direction = "positive" if r > 0 else "negative" if r < 0 else "no"
    return StatsResult(
        operation="correlation",
        n=n,
        statistics={"r": _r(r), "p_value": _r(pv, 12)},
        headline="r",
        method=f"{p.method.title()} correlation, two-sided test of r = 0",
        interpretation=[
            f"{_strength(r).capitalize()} {direction} association between {p.x_label} "
            f"and {p.y_label} (r = {r:.3f}).",
            _significance(pv),
        ],
        caveats=caveats,
    )


def _regression(p: RegressionInput) -> StatsResult:
    n = len(p.x)
    if _constant(p.x):
        raise ToolError("x is constant: a regression line is undefined")
    res = stats.linregress(p.x, p.y)
    slope, intercept = float(res.slope), float(res.intercept)
    caveats = [
        CORRELATION_NOT_CAUSATION,
        "Assumes a linear relation with independent, homoscedastic errors.",
        "Predictions outside the observed range of x are extrapolations.",
        *_sample_caveats(n),
    ]
    return StatsResult(
        operation="regression",
        n=n,
        statistics={
            "slope": _r(slope),
            "intercept": _r(intercept),
            "r_squared": _r(float(res.rvalue) ** 2),
            "p_value": _r(float(res.pvalue), 12),
            "slope_stderr": _r(float(res.stderr)),
        },
        headline="slope",
        method="Ordinary least squares, two-sided test of slope = 0",
        interpretation=[
            f"Each additional unit of {p.x_label} goes with a change of {slope:.4g} in "
            f"{p.y_label}.",
            f"The line explains {float(res.rvalue) ** 2 * 100:.1f} % of the variance of "
            f"{p.y_label}.",
            _significance(_r(float(res.pvalue), 12)),
        ],
        caveats=caveats,
    )


def _compare_means(p: CompareMeansInput) -> StatsResult:
    res = stats.ttest_ind(p.a, p.b, equal_var=False)
    t, pv = _r(float(res.statistic)), _r(float(res.pvalue), 12)
    mean_a, mean_b = float(np.mean(p.a)), float(np.mean(p.b))
    n = len(p.a) + len(p.b)
    return StatsResult(
        operation="compare_means",
        n=n,
        statistics={
            "mean_a": _r(mean_a),
            "mean_b": _r(mean_b),
            "difference": _r(mean_a - mean_b),
            "t": t,
            "p_value": pv,
        },
        headline="difference",
        method="Welch's two-sample t-test (unequal variances), two-sided",
        interpretation=[
            f"Mean of {p.a_label} minus mean of {p.b_label}: {mean_a - mean_b:.4g}.",
            _significance(pv),
        ],
        caveats=[
            "Assumes independent samples and roughly normal means (large samples help).",
            "A significant difference says nothing about its cause or its practical size.",
            *_sample_caveats(min(len(p.a), len(p.b))),
        ],
    )


def analyze(params: AnalyzeInput) -> StatsResult:
    """Run one statistical analysis."""
    p = params.root
    handlers: dict[str, Callable[[Any], StatsResult]] = {
        "describe": _describe,
        "correlation": _correlation,
        "regression": _regression,
        "compare_means": _compare_means,
    }
    return handlers[p.operation](p)


# --------------------------------------------------------------------------- verification


def _independent(p: StatsRequest) -> float | None:
    """The headline statistic, recomputed with plain NumPy formulas."""
    if isinstance(p, DescribeInput):
        return float(np.sum(p.values) / len(p.values))
    if isinstance(p, CompareMeansInput):
        return float(np.sum(p.a) / len(p.a) - np.sum(p.b) / len(p.b))
    x, y = np.asarray(p.x, dtype=float), np.asarray(p.y, dtype=float)
    if isinstance(p, CorrelationInput):
        if _constant(p.x) or _constant(p.y):
            return None
        if p.method == "spearman":
            x, y = _ranks(x), _ranks(y)
        dx, dy = x - x.mean(), y - y.mean()
        return float((dx * dy).sum() / math.sqrt((dx**2).sum() * (dy**2).sum()))
    dx = x - x.mean()
    return float((dx * (y - y.mean())).sum() / (dx**2).sum())


def _ranks(v: np.ndarray) -> np.ndarray:
    """Average ranks (ties share the mean rank), without SciPy."""
    order = np.argsort(v, kind="mergesort")
    ranks = np.empty(len(v), dtype=float)
    sorted_v = v[order]
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and sorted_v[j + 1] == sorted_v[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def verify(params: VerifyInput) -> Verification:
    name = params.computed.headline
    expected = _r(_independent(params.request))
    actual = params.computed.statistics.get(name)
    tolerance = 1e-8 * max(1.0, abs(expected or 0.0))
    if expected is None or actual is None:
        diff = None
        consistent = expected is None and actual is None
    else:
        diff = abs(expected - actual)
        consistent = diff <= tolerance
    return Verification(
        consistent=consistent and params.computed.operation == params.request.operation,
        statistic=name,
        expected=expected,
        actual=actual,
        abs_difference=diff,
        tolerance=tolerance,
        method="independent recomputation of the headline statistic (plain NumPy)",
    )


# --------------------------------------------------------------------------- series


class Point(BaseModel):
    period: Annotated[int, Field(ge=1000, le=3000, description="Year.")]
    value: Number


class SeriesInput(_Input):
    series: Annotated[list[Point], Field(min_length=1, max_length=1000)]
    unit: str = ""


class SeriesChange(BaseModel):
    start_period: int
    end_period: int
    start_value: float
    end_value: float
    points: int
    change: float | None
    percent_change: float | None = Field(
        description="Decimal: 0.05 = 5 %.", json_schema_extra=RATIO
    )
    cagr: float | None = Field(
        description="Compound annual growth rate, decimal.", json_schema_extra=RATIO
    )
    unit: str
    method: str
    caveats: list[str]


def series_change(params: SeriesInput) -> SeriesChange:
    """Change between the first and last point of a yearly series, and its CAGR."""
    periods = [p.period for p in params.series]
    if periods != sorted(periods) or len(set(periods)) != len(periods):
        raise ToolError("The series must have strictly increasing years")
    first, last = params.series[0], params.series[-1]
    years = last.period - first.period
    caveats = []
    expected = years + 1
    if len(periods) != expected:
        caveats.append(f"The series has gaps: {len(periods)} of {expected} years.")
    change = pct = cagr = None
    if years > 0:
        change = _r(last.value - first.value)
        if first.value > 0:
            pct = _r(last.value / first.value - 1)
            if last.value >= 0:
                cagr = _r((last.value / first.value) ** (1 / years) - 1)
        else:
            caveats.append("Relative change is undefined because the start value is not positive.")
    else:
        caveats.append("A single year: there is no change to compute.")
    return SeriesChange(
        start_period=first.period,
        end_period=last.period,
        start_value=first.value,
        end_value=last.value,
        points=len(periods),
        change=change,
        percent_change=pct,
        cagr=cagr,
        unit=params.unit,
        method="change = end - start; percent = end / start - 1; "
        "CAGR = (end / start) ^ (1 / years) - 1",
        caveats=caveats,
    )


class PeriodValue(BaseModel):
    period: Annotated[str, Field(pattern=r"^\d{4}-((0[1-9]|1[0-2])|Q[1-4])$")]
    value: Number


class AnnualAggregateInput(_Input):
    observations: Annotated[list[PeriodValue], Field(min_length=4, max_length=12 * 100)]
    aggregation: Literal["mean", "sum"] = "mean"
    headline: Literal["change", "value"] = "change"
    start_year: int | None = Field(default=None, description="First year to report.")
    unit: str = ""


class YearValue(BaseModel):
    year: int
    value: float = Field(description="Annual mean or sum of the periods.")
    change: float | None = Field(
        description="Decimal change from the previous year: 0.01 = 1 %.", json_schema_extra=RATIO
    )


class AnnualAggregate(BaseModel):
    years: list[YearValue]
    aggregation: str
    headline: str = Field(description="Which figure answers the question: 'change' or 'value'.")
    average_change: float | None = Field(
        description="Mean of the yearly changes, decimal.", json_schema_extra=RATIO
    )
    latest_year: int
    latest_value: float
    latest_change: float | None = Field(json_schema_extra=RATIO)
    unit: str
    method: str
    caveats: list[str]


def annual_aggregate(params: AnnualAggregateInput) -> AnnualAggregate:
    """Annual mean or sum of a monthly or quarterly series, and its yearly change.

    Annual inflation is the change of the annual mean CPI; annual GDP is the sum of the
    quarters. Only complete years (12 months or 4 quarters) are used; others are reported.
    """
    by_year: dict[int, dict[str, float]] = {}
    kinds = {"Q" if "Q" in o.period else "M" for o in params.observations}
    if len(kinds) != 1:
        raise ToolError("Mixed monthly and quarterly periods")
    per_year = 4 if kinds == {"Q"} else 12
    for obs in params.observations:
        year, sub = int(obs.period[:4]), obs.period[5:]
        if sub in by_year.setdefault(year, {}):
            raise ToolError(f"Two values for {obs.period}")
        by_year[year][sub] = obs.value
    combine = (lambda v: sum(v) / per_year) if params.aggregation == "mean" else sum
    complete = {y: combine(list(p.values())) for y, p in by_year.items() if len(p) == per_year}
    incomplete = sorted(y for y, p in by_year.items() if len(p) != per_year)
    caveats = (
        [f"Incomplete years left out: {', '.join(map(str, incomplete))}."] if incomplete else []
    )
    start = params.start_year if params.start_year is not None else min(complete, default=0) + 1
    years = []
    for y in sorted(complete):
        if y < start:
            continue
        prev = complete.get(y - 1)
        change = _r(complete[y] / prev - 1) if prev else None
        years.append(YearValue(year=y, value=round(float(complete[y]), 10), change=change))
    if not years:
        raise ToolError("No complete year in the requested range")
    if years[0].change is None and params.headline == "change":
        caveats.append(
            f"No change for {years[0].year}: the previous year is incomplete or missing."
        )
    changes = [y.change for y in years if y.change is not None]
    unit = "months" if per_year == 12 else "quarters"
    return AnnualAggregate(
        years=years,
        aggregation=params.aggregation,
        headline=params.headline,
        average_change=_r(sum(changes) / len(changes)) if changes else None,
        latest_year=years[-1].year,
        latest_value=years[-1].value,
        latest_change=years[-1].change,
        unit=params.unit,
        method=f"annual value = {params.aggregation} of the {per_year} {unit}; "
        "change = value(year) / value(year - 1) - 1; computed from unrounded values",
        caveats=caveats,
    )


# --------------------------------------------------------------------------- registration


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "stats.analyze",
        description="Run one statistical analysis (describe, correlation, regression or "
        "compare_means), selected by `operation`.",
    )(analyze)
    registry.tool(
        "stats.verify",
        description="Recompute the headline statistic of a stats.analyze result independently.",
        kind=ValueKind.VALIDATED,
    )(verify)
    registry.tool(
        "stats.series_change",
        description="Absolute change, percent change and CAGR between the first and last "
        "years of a yearly series; checks order and reports gaps.",
    )(series_change)
    registry.tool(
        "stats.annual_aggregate",
        description="Annual mean or sum of a monthly or quarterly series and the yearly change "
        "(e.g. annual inflation from a monthly price index, annual GDP from quarters).",
    )(annual_aggregate)
