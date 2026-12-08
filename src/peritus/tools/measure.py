"""Measurements: significant figures, repeated measurements and propagation of uncertainty.

- `significant_figures`: counts the significant figures of a number as written, or rounds
  it (half away from zero, as taught at school) with `decimal.Decimal`.
- `repeated`: mean, sample standard deviation, standard error and the Student t interval
  (SciPy gives the t quantile).
- `propagate`: first-order (GUM) propagation u(f)² = Σ (∂f/∂xᵢ · u(xᵢ))² for independent
  inputs. The formula is read by the parser of `peritus.tools.symbolic` and SymPy computes
  the partial derivatives in its worker; the result is reported with the uncertainty
  rounded to two significant figures and the value to the same decimal place.

`measure.verify` recomputes the statistics with exact fractions and the partial
derivatives numerically (mpmath central differences).
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from peritus.errors import ToolError
from peritus.tools import symbolic
from peritus.tools.registry import ToolRegistry
from peritus.verify import Check, Tolerance, Verification, check, exact, verification

MAX_VALUES = 1000
MAX_VARIABLES = 8


def _decimal(text: str) -> Decimal:
    t = text.strip().replace(" ", "").replace("'", "").replace("’", "").replace("−", "-")
    if "," in t and "." not in t:
        t = t.replace(",", ".")
    t = t.replace("×10^", "e").replace("x10^", "e").replace("*10^", "e")
    try:
        d = Decimal(t)
    except InvalidOperation as exc:
        raise ToolError(f"'{text}' is not a number") from exc
    if not d.is_finite():
        raise ToolError(f"'{text}' is not a finite number")
    return d


def significant(d: Decimal, written: str | None = None) -> int:
    """Significant figures of a number as written: 0.00450 -> 3, 1200 -> 2, 1200. -> 4.
    Trailing zeros of a whole number written without a decimal point are not counted."""
    if d.is_zero():
        return 1
    digits = list(d.as_tuple().digits)
    while digits and digits[0] == 0:
        digits.pop(0)
    exponent = d.as_tuple().exponent
    plain_whole = written is not None and not any(c in written for c in ".,eE^")
    if plain_whole and isinstance(exponent, int) and exponent == 0:
        while len(digits) > 1 and digits[-1] == 0:
            digits.pop()
    return len(digits)


def round_sig(d: Decimal, figures: int) -> Decimal:
    if d.is_zero():
        return d
    exponent = d.adjusted() - figures + 1
    rounded = d.quantize(Decimal(1).scaleb(exponent), rounding=ROUND_HALF_UP)
    if rounded.adjusted() > d.adjusted():  # 9.96 -> 10.0 gained a digit
        rounded = rounded.quantize(Decimal(1).scaleb(exponent + 1), rounding=ROUND_HALF_UP)
    return rounded


def show(d: Decimal) -> str:
    """Plain notation when it keeps the significant zeros, otherwise a x 10^n."""
    exponent = d.as_tuple().exponent
    assert isinstance(exponent, int)
    if exponent > 0:
        mantissa = d.scaleb(-d.adjusted())
        return f"{mantissa} x 10^{d.adjusted()}"
    if d.adjusted() < -4:
        return f"{d.scaleb(-d.adjusted())} x 10^{d.adjusted()}"
    return format(d, "f")


def report(value: float, u: float) -> tuple[str, str, int]:
    """(value, uncertainty, decimals): uncertainty at 2 significant figures, value to the
    same decimal place."""
    if u <= 0 or not math.isfinite(u):
        return (f"{value:.6g}", "0", 0)
    du = round_sig(Decimal(repr(u)), 2)
    exponent = du.as_tuple().exponent
    assert isinstance(exponent, int)
    dv = Decimal(repr(value)).quantize(Decimal(1).scaleb(exponent), rounding=ROUND_HALF_UP)
    return show(dv), show(du), max(0, -exponent)


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SigFigInput(_Op):
    operation: Literal["significant_figures"]
    number: str = Field(
        max_length=40, description="The number exactly as written, e.g. '0.004500'."
    )
    figures: int | None = Field(default=None, ge=1, le=15, description="Round to this many "
                                "significant figures; empty to count them.")  # fmt: skip


class RepeatedInput(_Op):
    operation: Literal["repeated"]
    values: list[float] = Field(min_length=2, max_length=MAX_VALUES, description="Measured values.")
    confidence: float = Field(default=0.95, gt=0.5, lt=1, description="e.g. 0.95.")
    unit: str | None = Field(default=None, max_length=20)


class Measured(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float
    uncertainty: float = Field(ge=0, description="Standard uncertainty (± value).")


class PropagateInput(_Op):
    operation: Literal["propagate"]
    expression: str = Field(max_length=symbolic.MAX_CHARS,
                            description="Formula of the result, e.g. m / (pi*r^2*h).")  # fmt: skip
    variables: dict[str, Measured] = Field(min_length=1, max_length=MAX_VARIABLES,
                                           description="Each letter's value and uncertainty.")  # fmt: skip
    unit: str | None = Field(default=None, max_length=20)


MeasureRequest = Annotated[
    SigFigInput | RepeatedInput | PropagateInput, Field(discriminator="operation")
]


class MeasureInput(RootModel[MeasureRequest]):
    """One measurement calculation, selected by `operation`."""


class Contribution(BaseModel):
    name: str
    derivative: str = Field(description="∂f/∂x, by SymPy.")
    sensitivity: float = Field(description="∂f/∂x at the measured values.")
    uncertainty: float
    component: float = Field(description="|∂f/∂x| x u(x).")
    variance_share: float = Field(description="Share of u(f)², 0 to 1.")


class MeasureResult(BaseModel):
    operation: str
    magnitude: float = Field(description="Rounded number, mean or result of the formula.")
    uncertainty: float | None = Field(default=None, description="Standard uncertainty.")
    unit: str | None = None
    text: str = Field(description="As written in a report, e.g. 9.81 ± 0.12.")
    figures: int | None = Field(default=None, description="Significant figures.")
    n: int | None = None
    std_dev: float | None = None
    std_error: float | None = None
    t_value: float | None = None
    interval_half_width: float | None = None
    interval_low: float | None = None
    interval_high: float | None = None
    relative_uncertainty: float | None = None
    contributions: list[Contribution] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _sigfig(p: SigFigInput) -> MeasureResult:
    d = _decimal(p.number)
    count = significant(d, p.number)
    if p.figures is None:
        steps = ["Leading zeros do not count; zeros after the decimal point do."]
        notes = []
        exponent = d.as_tuple().exponent
        if (
            isinstance(exponent, int)
            and exponent == 0
            and d == d.to_integral()
            and str(abs(d)).endswith("0")
        ):
            notes.append("Trailing zeros of a whole number without a decimal point are "
                         "ambiguous; write it in scientific notation to show them.")  # fmt: skip
        return MeasureResult(operation=p.operation, magnitude=float(d), text=p.number.strip(),
                             figures=count, steps=steps, notes=notes)  # fmt: skip
    r = round_sig(d, p.figures)
    return MeasureResult(
        operation=p.operation, magnitude=float(r), text=show(r), figures=p.figures,
        steps=[f"{p.number.strip()} has {count} significant figures",
               f"Rounded to {p.figures} (half away from zero): {show(r)}"],
    )  # fmt: skip


def _repeated(p: RepeatedInput) -> MeasureResult:
    from scipy import stats

    n = len(p.values)
    mean = math.fsum(p.values) / n
    var = math.fsum((x - mean) ** 2 for x in p.values) / (n - 1)
    sd = math.sqrt(var)
    sem = sd / math.sqrt(n)
    t = float(stats.t.ppf((1 + p.confidence) / 2, n - 1))
    half = t * sem
    v, u, _ = report(mean, sem)
    pct = f"{p.confidence * 100:g} %"
    unit = f" {p.unit}" if p.unit else ""
    return MeasureResult(
        operation=p.operation, magnitude=mean, uncertainty=sem, unit=p.unit,
        text=f"{v} ± {u}{unit}", n=n, std_dev=sd, std_error=sem, t_value=t,
        interval_half_width=half, interval_low=mean - half, interval_high=mean + half,
        relative_uncertainty=sem / abs(mean) if mean else None,
        steps=[f"Mean = sum / n = {mean:.10g}",
               f"Sample standard deviation s (n - 1) = {sd:.6g}",
               f"Standard error s / sqrt(n) = {sem:.6g}",
               f"{pct} interval: mean ± t({n - 1}) x SE = {mean:.6g} ± {t:.4f} x {sem:.6g} "
               f"= [{mean - half:.6g}, {mean + half:.6g}]"],
        notes=["± is the standard error (one standard uncertainty), rounded to 2 "
               "significant figures."] + (["Fewer than 5 values: the interval is wide."]
                                         if n < 5 else []),
    )  # fmt: skip


def _propagate(p: PropagateInput) -> MeasureResult:
    tree = symbolic.parse(p.expression)
    used = symbolic.variables_of(tree)
    extra = sorted(set(p.variables) - used)
    if extra:
        raise ToolError(f"{', '.join(extra)} not in the formula")
    values = {k: str(exact(v.value)) for k, v in p.variables.items()}
    out = symbolic.WORKER.run("propagate", {"expression": p.expression, "values": values})
    rows = []
    for part in out["partials"]:
        u = p.variables[part["name"]].uncertainty
        rows.append((part, u, abs(part["at_point"]) * u))
    total = math.sqrt(math.fsum(c**2 for _, _, c in rows))
    value = float(out["value"])
    contributions = [
        Contribution(name=part["name"], derivative=part["derivative"],
                     sensitivity=part["at_point"], uncertainty=u, component=c,
                     variance_share=(c**2 / total**2) if total else 0.0)
        for part, u, c in rows
    ]  # fmt: skip
    v_text, u_text, _ = report(value, total)
    unit = f" {p.unit}" if p.unit else ""
    top = max(contributions, key=lambda c: c.component)
    return MeasureResult(
        operation=p.operation, magnitude=value, uncertainty=total, unit=p.unit,
        text=f"{v_text} ± {u_text}{unit}",
        relative_uncertainty=total / abs(value) if value else None,
        contributions=contributions,
        steps=[f"f = {p.expression} = {value:.10g}",
               *(f"df/d{c.name} = {c.derivative} = {c.sensitivity:.6g}; "
                 f"x u({c.name}) = {c.component:.6g}" for c in contributions),
               f"u(f) = sqrt(sum of squares) = {total:.6g}"],
        notes=["First-order propagation for independent inputs (GUM).",
               f"Largest contribution: {top.name} ({top.variance_share * 100:.0f} % of the "
               "variance)."],
    )  # fmt: skip


def compute(params: MeasureInput) -> MeasureResult:
    p = params.root
    if isinstance(p, SigFigInput):
        return _sigfig(p)
    if isinstance(p, RepeatedInput):
        return _repeated(p)
    return _propagate(p)


class VerifyInput(BaseModel):
    request: MeasureRequest
    computed: MeasureResult


def verify(params: VerifyInput) -> Verification:
    p, r = params.request, params.computed
    checks: list[Check] = []
    conditions: dict[str, bool] = {}
    tol = Tolerance(relative=1e-9, absolute=1e-12)
    if isinstance(p, SigFigInput):
        d = _decimal(p.number)
        if p.figures is None:
            mantissa = p.number.strip().lower().split("e")[0].split("x")[0].split("*")[0]
            digits = "".join(c for c in mantissa if c.isdigit()).lstrip("0")
            if not any(c in mantissa for c in ".,"):
                digits = digits.rstrip("0") or digits[:1]
            checks.append(
                check("figures counted again", len(digits) or 1, r.figures or 0, Tolerance())
            )
        else:
            rounded = (
                Fraction(r.text.replace(" x 10^", "e")) if "x 10^" in r.text else Fraction(r.text)
            )
            step = Fraction(10) ** (d.adjusted() - p.figures + 1)
            conditions["within half a unit of the last figure"] = (
                abs(rounded - Fraction(d)) <= step / 2 + step / 10
            )
            checks.append(check("rounded value", rounded, r.magnitude, tol))
    elif isinstance(p, RepeatedInput):
        xs = [exact(x) for x in p.values]
        n = len(xs)
        mean = sum(xs, Fraction(0)) / n
        var = sum(((x - mean) ** 2 for x in xs), Fraction(0)) / (n - 1)
        checks.append(check("mean (fractions)", mean, r.magnitude, tol))
        checks.append(check("variance (fractions)", var, (r.std_dev or 0) ** 2, tol))
        checks.append(check("standard error² = s²/n", var / n, (r.std_error or 0) ** 2, tol))
    else:
        values = {k: str(exact(v.value)) for k, v in p.variables.items()}
        again = symbolic.WORKER.run("verify_propagate",
                                    {"expression": p.expression, "values": values})  # fmt: skip
        num_tol = Tolerance(relative=1e-8, absolute=1e-12)
        checks.append(check("value (mpmath)", again["value"], r.magnitude, num_tol))
        total = 0.0
        for c in r.contributions:
            checks.append(check(f"df/d{c.name} (numerical)", again["partials"][c.name],
                                c.sensitivity, num_tol))  # fmt: skip
            total += (again["partials"][c.name] * p.variables[c.name].uncertainty) ** 2
        checks.append(check("u(f) from numerical derivatives", math.sqrt(total),
                            r.uncertainty or 0, num_tol))  # fmt: skip
    return verification(
        checks,
        "statistics again with exact fractions; partial derivatives numerically with mpmath",
        conditions=conditions,
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "measure.compute",
        description="Significant figures, mean ± standard error of repeated measurements, "
        "propagation of uncertainty through a formula.",
    )(compute)
    registry.tool(
        "measure.verify",
        description="Recompute a measure.compute result (fractions, numerical derivatives).",
        kind="validated",
    )(verify)
