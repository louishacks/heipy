"""School physics formulas with units: free fall, Ohm's law, energy, power, pressure, ...

Each formula is a fixed entry of `FORMULAS` (the model only picks its id and copies the
values and units the request gives). Units are converted to SI with the exact factors of
`UNITS`; SymPy rearranges the formula for the unknown and computes it. `physics.verify`
puts the result back into the original formula with plain fraction arithmetic, without
SymPy.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from peritus.errors import ToolError
from peritus.tools.registry import ToolRegistry
from peritus.verify import Tolerance, Verification, check, verification

# dimension -> unit -> factor to the SI unit (first entry)
UNITS: dict[str, dict[str, Fraction]] = {
    "length": {"m": Fraction(1), "km": Fraction(1000), "cm": Fraction(1, 100),
               "mm": Fraction(1, 1000)},
    "time": {"s": Fraction(1), "ms": Fraction(1, 1000), "min": Fraction(60), "h": Fraction(3600)},
    "mass": {"kg": Fraction(1), "g": Fraction(1, 1000), "t": Fraction(1000)},
    "speed": {"m/s": Fraction(1), "km/h": Fraction(5, 18)},
    "acceleration": {"m/s2": Fraction(1)},
    "voltage": {"V": Fraction(1), "mV": Fraction(1, 1000), "kV": Fraction(1000)},
    "current": {"A": Fraction(1), "mA": Fraction(1, 1000)},
    "resistance": {"ohm": Fraction(1), "kohm": Fraction(1000), "Mohm": Fraction(10**6)},
    "power": {"W": Fraction(1), "kW": Fraction(1000), "MW": Fraction(10**6)},
    "energy": {"J": Fraction(1), "kJ": Fraction(1000), "MJ": Fraction(10**6),
               "Wh": Fraction(3600), "kWh": Fraction(3_600_000)},
    "force": {"N": Fraction(1), "kN": Fraction(1000)},
    "pressure": {"Pa": Fraction(1), "hPa": Fraction(100), "kPa": Fraction(1000),
                 "bar": Fraction(100_000)},
    "area": {"m2": Fraction(1), "cm2": Fraction(1, 10**4), "mm2": Fraction(1, 10**6)},
    "volume": {"m3": Fraction(1), "dm3": Fraction(1, 1000), "L": Fraction(1, 1000),
               "cm3": Fraction(1, 10**6), "mL": Fraction(1, 10**6)},
    "density": {"kg/m3": Fraction(1), "g/cm3": Fraction(1000), "kg/L": Fraction(1000)},
    "specific_heat": {"J/(kg*K)": Fraction(1), "kJ/(kg*K)": Fraction(1000)},
    "temperature_difference": {"K": Fraction(1), "°C": Fraction(1)},
}  # fmt: skip
_ALIASES = {"l": "L", "ml": "mL", "Ω": "ohm", "kΩ": "kohm", "MΩ": "Mohm", "kmh": "km/h",
            "kph": "km/h", "sec": "s", "C": "°C", "degC": "°C", "J/kgK": "J/(kg*K)",
            "J/(kgK)": "J/(kg*K)", "kJ/kgK": "kJ/(kg*K)", "kJ/(kgK)": "kJ/(kg*K)"}  # fmt: skip

STANDARD_GRAVITY = Fraction(981, 100)  # m/s², rounded from 9.80665 as in school formula books


@dataclass(frozen=True)
class Formula:
    title: str
    lhs: str
    factor: Fraction  # lhs = factor * product of rhs variables ** exponent
    rhs: dict[str, int]
    dimensions: dict[str, str]

    @property
    def equation(self) -> str:
        parts = [("" if self.factor.numerator == 1 else f"{self.factor.numerator}*")]
        terms = []
        for v, k in self.rhs.items():
            if k == 1:
                terms.append(v)
            elif k > 0:
                terms.append(f"{v}^{k}")
        num = "*".join(terms) or "1"
        den = [v if k == -1 else f"{v}^{-k}" for v, k in self.rhs.items() if k < 0]
        if self.factor.denominator != 1:
            den.insert(0, str(self.factor.denominator))
        text = parts[0] + num
        if den:
            text += "/" + ("*".join(den) if len(den) == 1 else "(" + "*".join(den) + ")")
        return f"{self.lhs} = {text}"

    @property
    def variables(self) -> list[str]:
        return [self.lhs, *self.rhs]


def _f(
    title: str, lhs: str, factor: Fraction, rhs: dict[str, int], dims: dict[str, str]
) -> Formula:
    return Formula(title, lhs, factor, rhs, dims)


FORMULAS: dict[str, Formula] = {
    "free_fall_distance": _f("Free fall: distance", "h", Fraction(1, 2), {"g": 1, "t": 2},
                             {"h": "length", "g": "acceleration", "t": "time"}),
    "free_fall_speed": _f("Free fall: speed", "v", Fraction(1), {"g": 1, "t": 1},
                          {"v": "speed", "g": "acceleration", "t": "time"}),
    "speed": _f("Constant speed", "v", Fraction(1), {"d": 1, "t": -1},
                {"v": "speed", "d": "length", "t": "time"}),
    "acceleration": _f("Acceleration from rest", "a", Fraction(1), {"v": 1, "t": -1},
                       {"a": "acceleration", "v": "speed", "t": "time"}),
    "newton": _f("Force (Newton's second law)", "F", Fraction(1), {"m": 1, "a": 1},
                 {"F": "force", "m": "mass", "a": "acceleration"}),
    "weight": _f("Weight", "F", Fraction(1), {"m": 1, "g": 1},
                 {"F": "force", "m": "mass", "g": "acceleration"}),
    "ohm": _f("Ohm's law", "U", Fraction(1), {"R": 1, "I": 1},
              {"U": "voltage", "R": "resistance", "I": "current"}),
    "electric_power": _f("Electric power", "P", Fraction(1), {"U": 1, "I": 1},
                         {"P": "power", "U": "voltage", "I": "current"}),
    "kinetic_energy": _f("Kinetic energy", "E", Fraction(1, 2), {"m": 1, "v": 2},
                         {"E": "energy", "m": "mass", "v": "speed"}),
    "potential_energy": _f("Potential energy", "E", Fraction(1), {"m": 1, "g": 1, "h": 1},
                           {"E": "energy", "m": "mass", "g": "acceleration", "h": "length"}),
    "work": _f("Mechanical work", "W", Fraction(1), {"F": 1, "d": 1},
               {"W": "energy", "F": "force", "d": "length"}),
    "power": _f("Power (energy per time)", "P", Fraction(1), {"E": 1, "t": -1},
                {"P": "power", "E": "energy", "t": "time"}),
    "pressure": _f("Pressure", "p", Fraction(1), {"F": 1, "A": -1},
                   {"p": "pressure", "F": "force", "A": "area"}),
    "density": _f("Density", "rho", Fraction(1), {"m": 1, "V": -1},
                  {"rho": "density", "m": "mass", "V": "volume"}),
    "heat": _f("Heat (specific heat capacity)", "Q", Fraction(1), {"m": 1, "c": 1, "T": 1},
               {"Q": "energy", "m": "mass", "c": "specific_heat", "T": "temperature_difference"}),
}  # fmt: skip
FormulaId = Literal[
    "free_fall_distance", "free_fall_speed", "speed", "acceleration", "newton", "weight",
    "ohm", "electric_power", "kinetic_energy", "potential_energy", "work", "power",
    "pressure", "density", "heat",
]  # fmt: skip


def _unit(dimension: str, unit: str | None) -> tuple[str, Fraction]:
    table = UNITS[dimension]
    if unit is None or not unit.strip():
        si = next(iter(table))
        return si, table[si]
    u = unit.strip().replace("²", "2").replace("³", "3").replace("^", "").replace("·", "*")
    u = re.sub(r"\s+", "", u)
    u = _ALIASES.get(u, u)
    if u not in table:  # case matters: mW is not MW
        raise ToolError(f"Unit '{unit}' is not a unit of {dimension}: use {', '.join(table)}")
    return u, table[u]


class Quantity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float = Field(description="The number as stated.")
    unit: str | None = Field(default=None, max_length=20, description="Unit as stated, e.g. km/h.")


class PhysicsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    formula: FormulaId
    known: dict[str, Quantity] = Field(
        max_length=6,
        description="Known values by the formula's letter, e.g. {'t': {'value': 3, 'unit': "
        "'s'}}. g defaults to 9.81 m/s².",
    )
    unknown: str | None = Field(
        default=None, max_length=5, description="Letter to compute; default: the missing one."
    )
    unit: str | None = Field(default=None, max_length=20, description="Unit of the answer.")


class PhysicsResult(BaseModel):
    formula: str
    title: str
    equation: str = Field(description="The formula, e.g. h = g*t^2/2.")
    solved: str = Field(description="The formula solved for the unknown, by SymPy.")
    unknown: str
    magnitude: float = Field(description="Result in `unit`.")
    unit: str
    magnitude_si: float
    unit_si: str
    inputs_si: dict[str, float] = Field(description="Every known value in SI units.")
    assumed: list[str] = Field(description="Constants not given in the request.")
    steps: list[str]


def _prepare(
    params: PhysicsInput,
) -> tuple[Formula, str, dict[str, Fraction], list[str], list[str]]:
    f = FORMULAS[params.formula]
    extra = sorted(set(params.known) - set(f.variables))
    if extra:
        raise ToolError(f"{params.formula} has no {extra}: its letters are {f.variables}")
    known = dict(params.known)
    assumed = []
    if "g" in f.variables and "g" not in known and params.unknown != "g":
        known["g"] = Quantity(value=float(STANDARD_GRAVITY), unit="m/s2")
        assumed.append("g = 9.81 m/s² (standard gravity 9.80665 m/s², rounded)")
    missing = [v for v in f.variables if v not in known]
    unknown = params.unknown or (missing[0] if len(missing) == 1 else "")
    if not unknown or unknown not in f.variables:
        raise ToolError(f"Give every value of {f.equation} but one (missing: {missing})")
    if unknown in known:
        raise ToolError(f"'{unknown}' is both given and asked")
    if missing != [unknown]:
        raise ToolError(f"Missing value(s) for {[m for m in missing if m != unknown]}")
    si: dict[str, Fraction] = {}
    steps: list[str] = []
    for name, q in known.items():
        unit, factor = _unit(f.dimensions[name], q.unit)
        value = Fraction(str(q.value))
        if value <= 0 and f.dimensions[name] != "temperature_difference":
            raise ToolError(f"{name} must be positive")
        si[name] = value * factor
        si_unit = next(iter(UNITS[f.dimensions[name]]))
        if factor != 1:
            steps.append(f"{name} = {_num(value)} {unit} = {_num(si[name])} {si_unit}")
    return f, unknown, si, assumed, steps


def _num(x: Fraction | float) -> str:
    v = float(x)
    text = f"{v:.10g}"
    return text if "e" not in text else f"{v:.6g}"


def compute(params: PhysicsInput) -> PhysicsResult:
    import sympy as sp

    f, unknown, si, assumed, steps = _prepare(params)
    symbols = {v: sp.Symbol(v, positive=True) for v in f.variables}
    rhs = sp.Rational(f.factor.numerator, f.factor.denominator) * sp.Mul(
        *(symbols[v] ** k for v, k in f.rhs.items())
    )
    solutions = sp.solve(sp.Eq(symbols[f.lhs], rhs), symbols[unknown])
    if len(solutions) != 1:
        raise ToolError(f"Cannot solve {f.equation} for {unknown}")
    solved = solutions[0]
    display = solved
    if unknown != f.lhs and abs(f.rhs[unknown]) != 1:
        # sqrt(2*E/m) rather than SymPy's sqrt(2)*sqrt(E)/sqrt(m)
        k = f.rhs[unknown]
        inner = symbols[f.lhs] / (rhs / symbols[unknown] ** k)
        display = sp.Pow(inner, sp.Rational(1, k), evaluate=False)
        if sp.simplify(display.doit() - solved) != 0:  # pragma: no cover - same formula
            display = solved
    value = solved.subs(
        {symbols[k]: sp.Rational(v.numerator, v.denominator) for k, v in si.items()}
    )
    value_si = float(value.evalf(30))
    if (
        not math.isfinite(value_si)
        or value_si <= 0
        and f.dimensions[unknown] != "temperature_difference"
    ):
        raise ToolError("The values give no physical result")
    dimension = f.dimensions[unknown]
    unit_si = next(iter(UNITS[dimension]))
    unit, factor = _unit(dimension, params.unit)
    result = value_si / float(factor)
    solved_text = f"{unknown} = {str(display).replace('**', '^')}"
    shown = ", ".join(f"{k} = {_num(v)}" for k, v in si.items())
    steps = [f"Formula: {f.equation}", f"Solved for {unknown}: {solved_text}", *steps]
    steps.append(f"Values in SI units: {shown}")
    steps.append(f"{unknown} = {_num(value_si)} {unit_si}")
    if unit != unit_si:
        steps.append(f"{unknown} = {_num(value_si)} {unit_si} = {_num(result)} {unit}")
    return PhysicsResult(
        formula=params.formula,
        title=f.title,
        equation=f.equation,
        solved=solved_text,
        unknown=unknown,
        magnitude=result,
        unit=unit,
        magnitude_si=value_si,
        unit_si=unit_si,
        inputs_si={k: float(v) for k, v in si.items()},
        assumed=assumed,
        steps=steps,
    )


class VerifyInput(BaseModel):
    request: PhysicsInput
    computed: PhysicsResult


def verify(params: VerifyInput) -> Verification:
    """Both sides of the original formula with exact fractions (no SymPy)."""
    f, unknown, si, _, _ = _prepare(params.request)
    values: dict[str, Any] = dict(si)
    values[unknown] = Fraction(str(params.computed.magnitude_si))
    rhs = f.factor
    for v, k in f.rhs.items():
        rhs *= values[v] ** k
    _, factor = _unit(f.dimensions[unknown], params.request.unit)
    tolerance = Tolerance(relative=1e-9)
    return verification(
        [
            check(f"{f.equation} with every value", values[f.lhs], rhs, tolerance),
            check(
                f"{unknown} converted back to {params.computed.unit_si}",
                params.computed.magnitude_si,
                Fraction(str(params.computed.magnitude)) * factor,
                tolerance,
            ),
        ],
        "result substituted into the original formula with exact fractions",
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "physics.formula",
        description="Solve a school physics formula (free fall, Ohm, energy, power, pressure, "
        "density, heat) for its unknown, with unit conversion.",
    )(compute)
    registry.tool(
        "physics.verify",
        description="Put a physics.formula result back into the original formula.",
        kind="validated",
    )(verify)
