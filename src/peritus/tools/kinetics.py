"""Enzyme kinetics and growth curves.

- `michaelis_menten`: Km and Vmax fitted to v = Vmax S / (Km + S) by non-linear least
  squares (SciPy `curve_fit`), with standard errors and R². The Lineweaver-Burk
  (1/v against 1/S) estimate is shown for comparison only: it weighs the lowest
  concentrations too much.
- `growth`: exponential growth N = N0 e^(μt) fitted on ln N by least squares (or from two
  points): specific growth rate μ, doubling time ln 2 / μ, number of generations.

`kinetics.verify` refits Michaelis-Menten from another starting point (Eadie-Hofstee) and
checks that no nearby (Km, Vmax) gives a smaller sum of squares; growth is recomputed with
the closed-form regression in exact fractions on the logarithms.
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from peritus.errors import ToolError
from peritus.tools.registry import ToolRegistry
from peritus.verify import Check, Tolerance, Verification, check, verification

MAX_POINTS = 200


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MichaelisInput(_Op):
    operation: Literal["michaelis_menten"]
    substrate: list[float] = Field(min_length=3, max_length=MAX_POINTS,
                                   description="Substrate concentrations S.")  # fmt: skip
    rate: list[float] = Field(min_length=3, max_length=MAX_POINTS,
                              description="Initial rates v, in the same order.")  # fmt: skip
    substrate_unit: str | None = Field(default=None, max_length=20, description="e.g. mM.")
    rate_unit: str | None = Field(default=None, max_length=30, description="e.g. µmol/min.")


class GrowthInput(_Op):
    operation: Literal["growth"]
    times: list[float] = Field(min_length=2, max_length=MAX_POINTS,
                               description="Times of the measurements.")  # fmt: skip
    values: list[float] = Field(min_length=2, max_length=MAX_POINTS,
                                description="Cell counts, OD or biomass, in the same order.")  # fmt: skip
    time_unit: str = Field(default="h", max_length=10, description="e.g. h or min.")


KineticsRequest = Annotated[MichaelisInput | GrowthInput, Field(discriminator="operation")]


class KineticsInput(RootModel[KineticsRequest]):
    """Enzyme kinetics or a growth curve, selected by `operation`."""


class KineticsResult(BaseModel):
    operation: str
    n: int = Field(description="Number of points.")
    km: float | None = Field(default=None, description="Michaelis constant, unit of S.")
    km_se: float | None = None
    vmax: float | None = Field(default=None, description="Maximal rate, unit of v.")
    vmax_se: float | None = None
    km_lineweaver_burk: float | None = None
    vmax_lineweaver_burk: float | None = None
    growth_rate: float | None = Field(default=None, description="μ per time unit.")
    doubling_time: float | None = Field(default=None, description="ln 2 / μ.")
    generations: float | None = Field(default=None, description="Doublings over the data.")
    r_squared: float | None = None
    substrate_unit: str | None = None
    rate_unit: str | None = None
    time_unit: str | None = None
    formula: str
    steps: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _mm(s: Any, km: float, vmax: float) -> Any:
    return vmax * s / (km + s)


def _fit(s: list[float], v: list[float], start: tuple[float, float]) -> tuple[Any, Any]:
    import numpy as np
    from scipy.optimize import curve_fit

    try:
        params, cov = curve_fit(_mm, np.array(s), np.array(v), p0=start, maxfev=20_000)
    except (RuntimeError, ValueError) as exc:
        raise ToolError("The data do not follow Michaelis-Menten kinetics") from exc
    return params, cov


def _lineweaver(s: list[float], v: list[float]) -> tuple[float, float]:
    """Km, Vmax from the straight line 1/v = (Km/Vmax) (1/S) + 1/Vmax."""
    import numpy as np

    slope, intercept = np.polyfit(1 / np.array(s), 1 / np.array(v), 1)
    if intercept <= 0:
        return math.nan, math.nan
    return float(slope / intercept), float(1 / intercept)


def _michaelis(p: MichaelisInput) -> KineticsResult:
    import numpy as np

    if len(p.substrate) != len(p.rate):
        raise ToolError("Give as many rates as substrate concentrations")
    if min(p.substrate) <= 0 or min(p.rate) <= 0:
        raise ToolError("Concentrations and rates must be more than 0")
    if len(set(p.substrate)) < 3:
        raise ToolError("Give at least 3 different substrate concentrations")
    km_lb, vmax_lb = _lineweaver(p.substrate, p.rate)
    start = (km_lb, vmax_lb) if km_lb > 0 and vmax_lb > 0 else (
        float(np.median(p.substrate)), max(p.rate))  # fmt: skip
    (km, vmax), cov = _fit(p.substrate, p.rate, start)
    if km <= 0 or vmax <= 0:
        raise ToolError("The fit gives a negative Km or Vmax: the data do not saturate")
    pred = _mm(np.array(p.substrate), km, vmax)
    ss_res = float(np.sum((np.array(p.rate) - pred) ** 2))
    ss_tot = float(np.sum((np.array(p.rate) - np.mean(p.rate)) ** 2))
    se = np.sqrt(np.diag(cov)) if np.all(np.isfinite(cov)) else [math.nan, math.nan]
    su, ru = p.substrate_unit or "", p.rate_unit or ""
    notes = ["Km and Vmax come from the non-linear fit; Lineweaver-Burk is shown for "
             "comparison and is biased by the lowest concentrations."]  # fmt: skip
    if km > max(p.substrate):
        notes.append("Km is above the highest concentration measured: the curve does not "
                     "saturate and Vmax is uncertain. Measure at higher S.")  # fmt: skip
    return KineticsResult(
        operation=p.operation, n=len(p.rate), km=float(km), km_se=float(se[0]),
        vmax=float(vmax), vmax_se=float(se[1]),
        km_lineweaver_burk=None if math.isnan(km_lb) else km_lb,
        vmax_lineweaver_burk=None if math.isnan(vmax_lb) else vmax_lb,
        r_squared=1 - ss_res / ss_tot if ss_tot else None,
        substrate_unit=p.substrate_unit, rate_unit=p.rate_unit,
        formula="v = Vmax x S / (Km + S)",
        steps=[f"Non-linear least squares on {len(p.rate)} points",
               f"Km = {km:.6g} ± {se[0]:.3g} {su}".rstrip(),
               f"Vmax = {vmax:.6g} ± {se[1]:.3g} {ru}".rstrip(),
               f"Lineweaver-Burk: Km = {km_lb:.6g}, Vmax = {vmax_lb:.6g}"],
        notes=notes,
    )  # fmt: skip


def _regression(x: list[float], y: list[float]) -> tuple[float, float, float]:
    n = len(x)
    mx, my = math.fsum(x) / n, math.fsum(y) / n
    sxx = math.fsum((a - mx) ** 2 for a in x)
    sxy = math.fsum((a - mx) * (b - my) for a, b in zip(x, y, strict=True))
    syy = math.fsum((b - my) ** 2 for b in y)
    slope = sxy / sxx
    r2 = sxy * sxy / (sxx * syy) if syy else 1.0
    return slope, my - slope * mx, r2


def _growth(p: GrowthInput) -> KineticsResult:
    if len(p.times) != len(p.values):
        raise ToolError("Give as many values as times")
    if min(p.values) <= 0:
        raise ToolError("Growth values must be more than 0 (blank-corrected OD or counts)")
    if len(set(p.times)) < 2:
        raise ToolError("Give at least two different times")
    logs = [math.log(v) for v in p.values]
    mu, _, r2 = _regression(p.times, logs)
    if mu <= 0:
        raise ToolError("The values do not increase: no growth to measure")
    td = math.log(2) / mu
    span = max(p.times) - min(p.times)
    generations = mu * span / math.log(2)
    u = p.time_unit
    notes = []
    if len(p.values) > 2 and r2 < 0.98:
        notes.append(f"R² of ln(N) against t is {r2:.3f}: not all points are in exponential "
                     "phase. Keep only the exponential part.")  # fmt: skip
    return KineticsResult(
        operation=p.operation, n=len(p.values), growth_rate=mu, doubling_time=td,
        generations=generations, r_squared=r2 if len(p.values) > 2 else None, time_unit=u,
        formula="N = N0 x e^(μ t); doubling time = ln 2 / μ",
        steps=[f"Least squares of ln(N) against t: μ = {mu:.6g} per {u}",
               f"Doubling time = ln 2 / μ = {td:.6g} {u}",
               f"Generations over {span:g} {u} = μ x t / ln 2 = {generations:.4g}"],
        notes=notes,
    )  # fmt: skip


def compute(params: KineticsInput) -> KineticsResult:
    p = params.root
    return _michaelis(p) if isinstance(p, MichaelisInput) else _growth(p)


class VerifyInput(BaseModel):
    request: KineticsRequest
    computed: KineticsResult


def _sse(s: list[float], v: list[float], km: float, vmax: float) -> float:
    return math.fsum((b - vmax * a / (km + a)) ** 2 for a, b in zip(s, v, strict=True))


def verify(params: VerifyInput) -> Verification:
    p, r = params.request, params.computed
    checks: list[Check] = []
    conditions: dict[str, bool] = {}
    if isinstance(p, MichaelisInput):
        km, vmax = r.km or 0, r.vmax or 0
        # Eadie-Hofstee start: v = Vmax - Km (v / S)
        x = [b / a for a, b in zip(p.substrate, p.rate, strict=True)]
        slope, intercept, _ = _regression(x, p.rate)
        start = (-slope, intercept) if slope < 0 and intercept > 0 else (km * 2, vmax * 1.5)
        (km2, vmax2), _ = _fit(p.substrate, p.rate, start)
        tol = Tolerance(relative=1e-4)
        checks.append(check("Km refitted from the Eadie-Hofstee start", float(km2), km, tol))
        checks.append(check("Vmax refitted from the Eadie-Hofstee start", float(vmax2), vmax, tol))
        best = _sse(p.substrate, p.rate, km, vmax)
        conditions["no nearby Km, Vmax fits better"] = all(
            _sse(p.substrate, p.rate, km * (1 + dk), vmax * (1 + dv)) >= best * (1 - 1e-9)
            for dk in (-1e-3, 0, 1e-3)
            for dv in (-1e-3, 0, 1e-3)
        )
    else:
        xs = [Fraction(str(t)) for t in p.times]
        ys = [Fraction(math.log(v)) for v in p.values]
        n = len(xs)
        mx, my = sum(xs, Fraction(0)) / n, sum(ys, Fraction(0)) / n
        mu = sum(((a - mx) * (b - my) for a, b in zip(xs, ys, strict=True)), Fraction(0)) / sum(
            ((a - mx) ** 2 for a in xs), Fraction(0)
        )
        tol = Tolerance(relative=1e-9)
        checks.append(check("μ, regression in fractions", mu, r.growth_rate or 0, tol))
        checks.append(check("doubling time x μ = ln 2", math.log(2),
                            (r.doubling_time or 0) * (r.growth_rate or 0), tol))  # fmt: skip
    return verification(
        checks,
        "Michaelis-Menten refitted from another start and checked for a minimum; growth "
        "regression recomputed in fractions",
        conditions=conditions,
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "kinetics.compute",
        description="Michaelis-Menten Km and Vmax (non-linear fit) and exponential growth "
        "(growth rate, doubling time).",
    )(compute)
    registry.tool(
        "kinetics.verify",
        description="Refit and recompute a kinetics.compute result.",
        kind="validated",
    )(verify)
