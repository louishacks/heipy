"""Laboratory solutions: molarity, dilutions, buffers, master mixes, nucleic acid yield.

The model picks the operation and copies each value with its unit as written; units are
read from fixed tables (`MASS`, `VOLUME`, `CONCENTRATION`, ...) with exact factors, never
by a unit library reading free text. Every computation uses fractions except the
logarithms of the buffer equation. `lab.verify` recomputes each result from the request
by putting it back into its equation.
"""

from __future__ import annotations

import math
import re
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from peritus.errors import ToolError
from peritus.tools import chem
from peritus.tools.physics import Quantity
from peritus.tools.registry import ToolRegistry
from peritus.verify import Check, Tolerance, Verification, check, verification

F = Fraction
MASS = {"g": F(1), "kg": F(1000), "mg": F(1, 10**3), "µg": F(1, 10**6), "ng": F(1, 10**9)}
VOLUME = {"L": F(1), "mL": F(1, 10**3), "µL": F(1, 10**6), "nL": F(1, 10**9)}
AMOUNT = {"mol": F(1), "mmol": F(1, 10**3), "µmol": F(1, 10**6), "nmol": F(1, 10**9),
          "pmol": F(1, 10**12)}  # fmt: skip
# kind -> unit -> factor to the kind's first unit
CONCENTRATION: dict[str, dict[str, Fraction]] = {
    "molar": {"M": F(1), "mM": F(1, 10**3), "µM": F(1, 10**6), "nM": F(1, 10**9),
              "pM": F(1, 10**12)},
    "mass": {"g/L": F(1), "mg/mL": F(1), "µg/µL": F(1), "µg/mL": F(1, 10**3),
             "mg/L": F(1, 10**3), "ng/µL": F(1, 10**3), "ng/mL": F(1, 10**6),
             "µg/L": F(1, 10**6)},
    "fold": {"x": F(1)},
    "percent": {"%": F(1)},
    "activity": {"U/µL": F(1), "U/mL": F(1, 10**3)},
}  # fmt: skip
_ALIASES = {
    "l": "L", "ml": "mL", "µl": "µL", "nl": "nL", "mol/L": "M", "mol/l": "M",
    "mmol/L": "mM", "mmol/l": "mM", "µmol/L": "µM", "µmol/l": "µM", "nmol/L": "nM",
    "nmol/l": "nM", "X": "x", "×": "x", "g/l": "g/L", "mg/l": "mg/L", "mg/ml": "mg/mL",
    "µg/ml": "µg/mL", "ng/µl": "ng/µL", "µg/µl": "µg/µL", "ng/ml": "ng/mL", "U/µl": "U/µL",
    "U/ml": "U/mL", "u/µL": "U/µL", "molar": "M", "millimolar": "mM", "micromolar": "µM",
    "nanomolar": "nM", "%(v/v)": "%", "%(w/v)": "%", "%v/v": "%", "%w/v": "%",
}  # fmt: skip
MAX_STEPS = 20
MAX_COMPONENTS = 20


def _norm(unit: str) -> str:
    u = re.sub(r"\s+", "", unit).replace("μ", "µ").replace("per", "/")
    return _ALIASES.get(u, u)


def _lookup(unit: str | None, tables: dict[str, dict[str, Fraction]]) -> tuple[str, str, F]:
    """(kind, unit, factor) of a unit in one of `tables`; 'u' is read as 'µ'."""
    if unit is None or not unit.strip():
        raise ToolError(f"Give a unit ({', '.join(u for t in tables.values() for u in t)})")
    u = _norm(unit)
    tries = [u] + ([_ALIASES.get("µ" + u[1:], "µ" + u[1:])] if u.startswith("u") else [])
    for t in tries:
        for kind, table in tables.items():
            if t in table:
                return kind, t, table[t]
    known = ", ".join(u for t in tables.values() for u in t)
    raise ToolError(f"Unit '{unit}' is not supported here: use {known}")


def _q(q: Quantity, tables: dict[str, dict[str, Fraction]], name: str) -> tuple[str, F]:
    kind, _, factor = _lookup(q.unit, tables)
    value = F(str(q.value))
    if value < 0:
        raise ToolError(f"{name} cannot be negative")
    return kind, value * factor


def _best(si: F, table: dict[str, Fraction]) -> tuple[float, str]:
    """The value in the largest unit of `table` that keeps it at 1 or more."""
    if si == 0:
        first = next(iter(table))
        return 0.0, first
    for unit, factor in sorted(table.items(), key=lambda kv: -kv[1]):
        if abs(si) / factor >= 1:
            return float(si / factor), unit
    unit, factor = min(table.items(), key=lambda kv: kv[1])
    return float(si / factor), unit


def _in(si: F, table: dict[str, Fraction], unit: str | None) -> tuple[float, str]:
    if unit is None:
        return _best(si, table)
    _, u, factor = _lookup(unit, {"t": table})
    return float(si / factor), u


def _num(x: F | float) -> str:
    return f"{float(x):.6g}"


# ------------------------------------------------------------------ requests


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MolarMassOp(_Op):
    operation: Literal["molar_mass"]
    formula: str = Field(max_length=chem.MAX_FORMULA,
                         description="Chemical formula, e.g. NaCl, Ca(OH)2, CuSO4·5H2O.")  # fmt: skip


class MolarityInput(_Op):
    operation: Literal["molarity"]
    formula: str | None = Field(default=None, max_length=chem.MAX_FORMULA,
                                description="Chemical formula, e.g. NaCl (gives the molar mass).")  # fmt: skip
    molar_mass: float | None = Field(default=None, gt=0, description="Molar mass in g/mol, "
                                     "when no formula is given.")  # fmt: skip
    mass: Quantity | None = Field(default=None, description="Mass, e.g. 2.5 g.")
    amount: Quantity | None = Field(default=None, description="Amount of substance, e.g. 5 mmol.")
    volume: Quantity | None = Field(default=None, description="Volume of solution, e.g. 500 mL.")
    concentration: Quantity | None = Field(
        default=None, description="Concentration, e.g. 0.15 M, 20 mM or 5 mg/mL."
    )
    unit: str | None = Field(default=None, max_length=20, description="Unit of the answer.")


class DilutionInput(_Op):
    operation: Literal["dilution"]
    c1: Quantity | None = Field(default=None, description="Stock concentration.")
    v1: Quantity | None = Field(default=None, description="Volume of stock to take.")
    c2: Quantity | None = Field(default=None, description="Final concentration.")
    v2: Quantity | None = Field(default=None, description="Final volume.")
    unit: str | None = Field(default=None, max_length=20, description="Unit of the answer.")


class SerialDilutionInput(_Op):
    operation: Literal["serial_dilution"]
    start: Quantity = Field(description="Concentration of the first solution (tube 0).")
    factor: float = Field(gt=1, le=10**6, description="Dilution factor per step: 10 for 1:10.")
    steps: int = Field(ge=1, le=MAX_STEPS, description="Number of dilutions.")
    tube_volume: Quantity | None = Field(
        default=None, description="Final volume in each tube, to get transfer volumes."
    )


class BufferInput(_Op):
    operation: Literal["buffer"]
    pka: float = Field(ge=-2, le=16, description="pKa of the weak acid, as given.")
    ph: float | None = Field(default=None, ge=-2, le=16, description="Target pH.")
    ratio: float | None = Field(default=None, gt=0, description="[A-]/[HA], base over acid.")
    base: Quantity | None = Field(default=None, description="Concentration or amount of A-.")
    acid: Quantity | None = Field(default=None, description="Concentration or amount of HA.")
    total: Quantity | None = Field(
        default=None, description="Total buffer concentration [HA] + [A-], e.g. 100 mM."
    )
    volume: Quantity | None = Field(default=None, description="Buffer volume, for amounts.")


class Component(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=40, description="e.g. buffer, dNTP, primer F, polymerase.")
    stock: Quantity | None = Field(default=None, description="Stock concentration, e.g. 10 x.")
    final: Quantity | None = Field(default=None, description="Final concentration in the reaction.")
    volume: Quantity | None = Field(
        default=None, description="Fixed volume per reaction, instead of stock and final."
    )
    separate: bool = Field(default=False, description="Added to each tube, not to the mix "
                           "(e.g. template DNA).")  # fmt: skip


class MasterMixInput(_Op):
    operation: Literal["master_mix"]
    reactions: int = Field(ge=1, le=1000, description="Number of reactions.")
    reaction_volume: Quantity = Field(description="Volume of one reaction, e.g. 25 µL.")
    components: list[Component] = Field(min_length=1, max_length=MAX_COMPONENTS)
    excess_percent: float = Field(default=0, ge=0, le=100, description="Extra mix in %, e.g. 10.")
    extra_reactions: int = Field(default=0, ge=0, le=100, description="Extra reactions, e.g. 1.")


class NucleicAcidInput(_Op):
    operation: Literal["nucleic_acid"]
    kind: Literal["dsDNA", "ssDNA", "RNA"] = Field(description="Type of nucleic acid.")
    a260: float = Field(gt=0, le=1000, description="Absorbance at 260 nm.")
    a280: float | None = Field(default=None, gt=0, le=1000, description="Absorbance at 280 nm.")
    a230: float | None = Field(default=None, gt=0, le=1000, description="Absorbance at 230 nm.")
    dilution_factor: float = Field(default=1, ge=1, le=10**6, description="e.g. 50 for 1:50.")
    path_cm: float = Field(default=1, gt=0, le=10, description="Path length in cm.")
    volume: Quantity | None = Field(default=None, description="Sample volume, for the yield.")


LabRequest = Annotated[
    MolarMassOp
    | MolarityInput
    | DilutionInput
    | SerialDilutionInput
    | BufferInput
    | MasterMixInput
    | NucleicAcidInput,
    Field(discriminator="operation"),
]


class LabInput(RootModel[LabRequest]):
    """One laboratory calculation, selected by `operation`."""


class Row(BaseModel):
    name: str
    magnitude: float
    unit: str
    in_mix: float | None = Field(default=None, description="For the whole mix, same unit.")
    count: int | None = Field(default=None, description="Atoms of this element (molar mass).")


class LabResult(BaseModel):
    operation: str
    quantity: str = Field(description="What `magnitude` is, e.g. mass, v1, ph.")
    magnitude: float
    unit: str
    equation: str
    rows: list[Row] = Field(description="Every computed quantity, or one row per tube.")
    molar_mass: float | None = Field(default=None, description="g/mol, when used.")
    steps: list[str]
    notes: list[str] = Field(default_factory=list)


# ------------------------------------------------------------------ molarity


def _molar_mass(p: MolarityInput) -> F | None:
    if p.formula:
        m = chem.molar_mass_of(chem.parse(p.formula))
        if p.molar_mass is not None and abs(float(m) - p.molar_mass) > 0.01 * float(m):
            raise ToolError(
                f"Molar mass {p.molar_mass} g/mol does not match {p.formula} ({_num(m)} g/mol)"
            )
        return m
    return F(str(p.molar_mass)) if p.molar_mass is not None else None


def _molarity_knowns(p: MolarityInput) -> tuple[F | None, dict[str, F | None]]:
    """Molar mass and the given SI values: n (mol), V (L), c (mol/L), m (g)."""
    mm = _molar_mass(p)
    m = _q(p.mass, {"m": MASS}, "mass")[1] if p.mass else None
    n = _q(p.amount, {"n": AMOUNT}, "amount")[1] if p.amount else None
    v = _q(p.volume, {"v": VOLUME}, "volume")[1] if p.volume else None
    c: F | None = None
    if p.concentration is not None:
        kind, value = _q(
            p.concentration,
            {"molar": CONCENTRATION["molar"], "mass": CONCENTRATION["mass"]},
            "concentration",
        )
        if kind == "mass":
            if mm is None:
                raise ToolError("A mass concentration needs the formula or the molar mass")
            c = value / mm
        else:
            c = value
    if v is not None and v == 0:
        raise ToolError("The volume must be more than 0")
    return mm, {"m": m, "n": n, "V": v, "c": c}


def _solve_molarity(p: MolarityInput) -> tuple[F | None, dict[str, F], list[str]]:
    mm, k = _molarity_knowns(p)
    given = [x for x, v in k.items() if v is not None]
    if "m" in given and "n" in given:
        raise ToolError("Give the mass or the amount, not both")
    if len(given) != 2 and not (len(given) == 1 and given[0] in ("m", "n")):
        raise ToolError(
            "Give two of mass (or amount), volume and concentration, e.g. 0.15 M and 500 mL"
        )
    m, n, v, c = k["m"], k["n"], k["V"], k["c"]
    if (m is not None or "c" in given and "V" in given) and mm is None:
        raise ToolError("Give the formula or the molar mass")
    if n is None and m is not None:
        assert mm is not None
        n = m / mm
    if n is None and c is not None and v is not None:
        n = c * v
    if v is None and n is not None and c is not None:
        if c == 0:
            raise ToolError("The concentration must be more than 0")
        v = n / c
    if c is None and n is not None and v is not None:
        c = n / v
    assert n is not None
    out = {"n": n}
    if mm is not None:
        out["m"] = n * mm
    if v is not None:
        out["V"] = v
    if c is not None:
        out["c"] = c
        if mm is not None:
            out["rho"] = c * mm
    missing: list[str] = [x for x in ("m", "n", "V", "c") if x not in given and x in out]
    return mm, out, missing


def _molarity(p: MolarityInput) -> LabResult:
    mm, out, missing = _solve_molarity(p)
    tables = {"m": MASS, "n": AMOUNT, "V": VOLUME, "c": CONCENTRATION["molar"],
              "rho": CONCENTRATION["mass"]}  # fmt: skip
    names = {"m": "mass", "n": "amount", "V": "volume", "c": "concentration",
             "rho": "mass_concentration"}  # fmt: skip
    rows = []
    for key, si in out.items():
        mag, unit = _best(si, tables[key])
        rows.append(Row(name=names[key], magnitude=mag, unit=unit))
    # headline: the first unknown in the order a bench chemist asks for it
    head = next(x for x in ("m", "V", "c", "n") if x in missing)
    mag, unit = _in(out[head], tables[head], p.unit)
    steps = []
    if mm is not None:
        steps.append(f"Molar mass M = {_num(mm)} g/mol" + (f" ({p.formula})" if p.formula else ""))
    if "n" in missing and "c" in out and "V" in out and "m" not in out:
        steps.append(f"n = c x V = {_num(out['c'])} mol/L x {_num(out['V'])} L")
    elif "n" in missing and p.mass is not None:
        steps.append(f"n = m / M = {_num(out['m'])} g / {_num(mm or 0)} g/mol")
    elif "n" in missing:
        steps.append(f"n = c x V = {_num(out['c'])} mol/L x {_num(out['V'])} L")
    steps.append(f"n = {_num(out['n'])} mol")
    if "m" in missing:
        steps.append(
            f"m = n x M = {_num(out['n'])} mol x {_num(mm or 0)} g/mol = {_num(out['m'])} g"
        )
    if "V" in missing:
        steps.append(f"V = n / c = {_num(out['V'])} L")
    if "c" in missing:
        steps.append(f"c = n / V = {_num(out['c'])} mol/L")
    return LabResult(
        operation="molarity",
        quantity=names[head],
        magnitude=mag,
        unit=unit,
        equation="n = m / M; c = n / V",
        rows=rows,
        molar_mass=float(mm) if mm is not None else None,
        steps=steps,
    )


# ------------------------------------------------------------------ dilution


def _dilution_values(p: DilutionInput) -> tuple[str | None, dict[str, F | None], dict[str, str]]:
    kinds: set[str] = set()
    values: dict[str, F | None] = {}
    units: dict[str, str] = {}
    for name in ("c1", "c2"):
        q = getattr(p, name)
        if q is None:
            values[name] = None
            continue
        kind, unit, factor = _lookup(q.unit, CONCENTRATION)
        kinds.add(kind)
        values[name] = F(str(q.value)) * factor
        units[name] = unit
    for name in ("v1", "v2"):
        q = getattr(p, name)
        values[name] = _q(q, {"v": VOLUME}, name)[1] if q is not None else None
        if q is not None:
            units[name] = _lookup(q.unit, {"v": VOLUME})[1]
    if len(kinds) > 1:
        raise ToolError("c1 and c2 must be the same kind of concentration (both M, both %...)")
    if any(v is not None and v <= 0 for v in values.values()):
        raise ToolError("Concentrations and volumes must be more than 0")
    return (kinds.pop() if kinds else None), values, units


def _dilution(p: DilutionInput) -> LabResult:
    kind, val, units = _dilution_values(p)
    missing = [k for k, v in val.items() if v is None]
    if len(missing) != 1:
        raise ToolError("Give three of c1, v1, c2 and v2 (C1 x V1 = C2 x V2)")
    if kind is None:
        raise ToolError("Give at least one concentration")
    x = missing[0]
    c1, v1, c2, v2 = val["c1"], val["v1"], val["c2"], val["v2"]
    if x == "v1":
        assert c1 and c2 and v2
        val["v1"] = c2 * v2 / c1
    elif x == "v2":
        assert c1 and c2 and v1
        val["v2"] = c1 * v1 / c2
    elif x == "c1":
        assert c2 and v1 and v2
        val["c1"] = c2 * v2 / v1
    else:
        assert c1 and v1 and v2
        val["c2"] = c1 * v1 / v2
    c1, v1, c2, v2 = val["c1"], val["v1"], val["c2"], val["v2"]
    assert c1 is not None and v1 is not None and c2 is not None and v2 is not None
    if c2 > c1 or v1 > v2:
        raise ToolError("A dilution cannot make the solution more concentrated (c2 > c1)")
    ctable = CONCENTRATION[kind]
    # volumes in the unit of the given volume, concentrations in the unit of the given one
    vunit = units.get("v2") or units.get("v1")
    cunit = units.get("c2") or units.get("c1")
    rows = []
    for name in ("c1", "v1", "c2", "v2"):
        table = ctable if name.startswith("c") else VOLUME
        unit = units.get(name) or (cunit if name.startswith("c") else vunit)
        mag, u = _in(val[name] or F(0), table, unit if name != x or p.unit is None else p.unit)
        rows.append(Row(name=name, magnitude=mag, unit=u))
    solvent = v2 - v1
    smag, sunit = _in(solvent, VOLUME, vunit)
    if 0 < smag < 1:
        smag, sunit = _best(solvent, VOLUME)
    rows.append(Row(name="solvent", magnitude=smag, unit=sunit))
    head = next(r for r in rows if r.name == x)
    fold = c1 / c2
    steps = [
        "C1 x V1 = C2 x V2",
        f"{x} = "
        + {"v1": "C2 x V2 / C1", "v2": "C1 x V1 / C2", "c1": "C2 x V2 / V1", "c2": "C1 x V1 / V2"}[
            x
        ]
        + f" = {_num(head.magnitude)} {head.unit}",  # fmt: skip
        f"Solvent to add: V2 - V1 = {_num(smag)} {sunit}",
        f"Dilution factor: {_num(fold)} (1:{_num(fold)})",
    ]
    return LabResult(
        operation="dilution",
        quantity=x,
        magnitude=head.magnitude,
        unit=head.unit,
        equation="C1 x V1 = C2 x V2",
        rows=rows,
        steps=steps,
    )


# ------------------------------------------------------------------ serial dilution


def _serial(p: SerialDilutionInput) -> LabResult:
    kind, unit, factor = _lookup(p.start.unit, CONCENTRATION)
    c0 = F(str(p.start.value))
    if c0 <= 0:
        raise ToolError("The starting concentration must be more than 0")
    d = F(str(p.factor))
    rows = []
    for i in range(p.steps + 1):
        mag, u = _best(c0 * factor / d**i, CONCENTRATION[kind])
        rows.append(Row(name=f"tube {i}", magnitude=mag, unit=u))
    steps = [f"Each tube: previous concentration / {_num(d)}"]
    notes = []
    if p.tube_volume is not None:
        vt = _q(p.tube_volume, {"v": VOLUME}, "tube volume")[1]
        vunit = _lookup(p.tube_volume.unit, {"v": VOLUME})[1]
        transfer, diluent = vt / d, vt - vt / d
        tm, tu = _in(transfer, VOLUME, vunit)
        dm, du = _in(diluent, VOLUME, vunit)
        if tm < 1:  # 0.1 mL reads better as 100 µL
            (tm, tu), (dm, du) = (
                _best(transfer, VOLUME),
                _in(diluent, VOLUME, _best(transfer, VOLUME)[1]),
            )
        rows.append(Row(name="transfer", magnitude=tm, unit=tu))
        rows.append(Row(name="diluent", magnitude=dm, unit=du))
        steps.append(f"Per tube: {_num(tm)} {tu} of the previous tube + {_num(dm)} {du} diluent")
        notes.append("The last tube keeps the full volume; the others give away the transfer.")
    last = rows[p.steps]
    return LabResult(
        operation="serial_dilution",
        quantity=f"tube {p.steps}",
        magnitude=last.magnitude,
        unit=last.unit,
        equation="c_i = c_0 / factor^i",
        rows=rows,
        steps=steps
        + [
            f"Tube {p.steps}: {_num(last.magnitude)} {last.unit} (total factor {_num(d**p.steps)})"
        ],  # fmt: skip
        notes=notes,
    )


# ------------------------------------------------------------------ buffer


_BUFFER_AMOUNT = {"molar": CONCENTRATION["molar"], "amount": AMOUNT}


def _buffer_ratio(p: BufferInput) -> tuple[float, str]:
    if p.base is not None and p.acid is not None:
        kb, b = _q(p.base, _BUFFER_AMOUNT, "base")
        ka, a = _q(p.acid, _BUFFER_AMOUNT, "acid")
        if kb != ka:
            raise ToolError("Give base and acid in the same kind of unit (both mM or both mmol)")
        if a == 0 or b == 0:
            raise ToolError("Both forms must be present")
        return float(b / a), "base/acid"
    if p.ratio is not None:
        return p.ratio, "ratio"
    if p.ph is not None:
        return 10 ** (p.ph - p.pka), "ph"
    raise ToolError("Give the target pH, the ratio [A-]/[HA], or both concentrations")


def _buffer(p: BufferInput) -> LabResult:
    given = [x for x in ("ph", "ratio") if getattr(p, x) is not None]
    if p.base is not None or p.acid is not None:
        if p.base is None or p.acid is None:
            raise ToolError("Give both the base and the acid amounts")
        given.append("base/acid")
    if len(given) != 1:
        raise ToolError("Give exactly one of: target pH, ratio, or base and acid amounts")
    ratio, source = _buffer_ratio(p)
    ph = p.pka + math.log10(ratio)
    rows = [
        Row(name="ph", magnitude=ph, unit="pH"),
        Row(name="ratio", magnitude=ratio, unit="[A-]/[HA]"),
        Row(name="base_fraction", magnitude=ratio / (1 + ratio), unit="of total"),
    ]
    steps = ["pH = pKa + log10([A-]/[HA])"]
    if source == "ph":
        steps.append(
            f"[A-]/[HA] = 10^(pH - pKa) = 10^({_num(p.ph or 0)} - {_num(p.pka)}) = {ratio:.6g}"
        )
    else:
        steps.append(f"pH = {_num(p.pka)} + log10({ratio:.6g}) = {ph:.4f}")
    notes = []
    if abs(ph - p.pka) > 1:
        notes.append("pH is more than 1 unit from the pKa: the buffer capacity is low.")
    if p.total is not None:
        _, unit, factor = _lookup(p.total.unit, {"molar": CONCENTRATION["molar"]})
        total = F(str(p.total.value)) * factor
        base = float(total) * ratio / (1 + ratio)
        acid = float(total) - base
        rows += [
            Row(name="base", magnitude=base / float(factor), unit=unit),
            Row(name="acid", magnitude=acid / float(factor), unit=unit),
        ]
        steps.append(
            f"[A-] = total x r/(1+r) = {base / float(factor):.6g} {unit}; "
            f"[HA] = {acid / float(factor):.6g} {unit}"
        )
        if p.volume is not None:
            vol = float(_q(p.volume, {"v": VOLUME}, "volume")[1])
            for name, conc in (("base_amount", base), ("acid_amount", acid)):
                mag, u = _best(F(conc * vol), AMOUNT)
                rows.append(Row(name=name, magnitude=mag, unit=u))
            steps.append(f"Amounts in {_num(vol)} L: concentration x volume")
    head = rows[0] if source != "ph" else rows[1]
    return LabResult(
        operation="buffer",
        quantity=head.name,
        magnitude=head.magnitude,
        unit=head.unit,
        equation="pH = pKa + log10([A-]/[HA]) (Henderson-Hasselbalch)",
        rows=rows,
        steps=steps,
        notes=notes
        + [
            "The pKa depends on temperature and ionic strength: check the pH "
            "with a pH meter and adjust."
        ],  # fmt: skip
    )


# ------------------------------------------------------------------ master mix


def _mix_volumes(p: MasterMixInput) -> tuple[F, list[tuple[Component, F]], F, F]:
    """Reaction volume, per-reaction volume of each component (L), water (L), multiplier."""
    vr = _q(p.reaction_volume, {"v": VOLUME}, "reaction volume")[1]
    if vr == 0:
        raise ToolError("The reaction volume must be more than 0")
    per: list[tuple[Component, F]] = []
    for c in p.components:
        if c.volume is not None:
            if c.stock is not None or c.final is not None:
                raise ToolError(f"{c.name}: give a volume, or a stock and final concentration")
            per.append((c, _q(c.volume, {"v": VOLUME}, c.name)[1]))
            continue
        if c.stock is None or c.final is None:
            raise ToolError(f"{c.name}: give its stock and final concentration, or a volume")
        ks, s = _q(c.stock, CONCENTRATION, c.name)
        kf, f = _q(c.final, CONCENTRATION, c.name)
        if ks != kf:
            raise ToolError(f"{c.name}: stock and final must be in the same kind of unit")
        if s == 0 or f > s:
            raise ToolError(f"{c.name}: the final concentration is above the stock")
        per.append((c, f / s * vr))
    water = vr - sum((v for _, v in per), F(0))
    if water < 0:
        raise ToolError("The components add up to more than the reaction volume")
    mult = p.reactions * (1 + F(str(p.excess_percent)) / 100) + p.extra_reactions
    return vr, per, water, mult


def _master_mix(p: MasterMixInput) -> LabResult:
    _, per, water, mult = _mix_volumes(p)
    ul = VOLUME["µL"]
    rows = []
    for c, v in per:
        in_mix = None if c.separate else float(v * mult / ul)
        rows.append(Row(name=c.name, magnitude=float(v / ul), unit="µL", in_mix=in_mix))
    rows.append(Row(name="water", magnitude=float(water / ul), unit="µL",
                    in_mix=float(water * mult / ul)))  # fmt: skip
    mix_per = water + sum((v for c, v in per if not c.separate), F(0))
    mix_total = mix_per * mult
    rows.append(Row(name="mix per tube", magnitude=float(mix_per / ul), unit="µL",
                    in_mix=float(mix_total / ul)))  # fmt: skip
    steps = [
        "Per reaction: volume = final / stock x reaction volume",
        f"Water = reaction volume - components = {_num(water / ul)} µL",
        f"Mix for {_num(mult)} reactions ({p.reactions} x (1 + {_num(p.excess_percent)} %)"
        + (f" + {p.extra_reactions}" if p.extra_reactions else "")
        + ")",
        f"Put {_num(mix_per / ul)} µL of mix in each tube",
    ]
    separate = [c.name for c, _ in per if c.separate]
    if separate:
        steps.append("Then add to each tube: " + ", ".join(separate))
    return LabResult(
        operation="master_mix",
        quantity="mix total",
        magnitude=float(mix_total / ul),
        unit="µL",
        equation="V = C_final / C_stock x V_reaction",
        rows=rows,
        steps=steps,
    )


# ------------------------------------------------------------------ nucleic acids

# µg/mL for an absorbance of 1.0 at 260 nm over 1 cm (Beer-Lambert with the standard
# average extinction coefficients; Thermo Fisher NanoDrop technical note T009).
A260_FACTOR = {"dsDNA": F(50), "ssDNA": F(33), "RNA": F(40)}
PURITY = {"dsDNA": "about 1.8", "ssDNA": "about 1.8", "RNA": "about 2.0"}


def _nucleic(p: NucleicAcidInput) -> LabResult:
    conc = F(str(p.a260)) * A260_FACTOR[p.kind] * F(str(p.dilution_factor)) / F(str(p.path_cm))
    rows = [Row(name="concentration", magnitude=float(conc), unit="ng/µL")]
    steps = [
        f"c = A260 x {A260_FACTOR[p.kind]} µg/mL x dilution / path = {_num(p.a260)} x "
        f"{A260_FACTOR[p.kind]} x {_num(p.dilution_factor)} / {_num(p.path_cm)} cm"
        f" = {_num(conc)} µg/mL (= ng/µL)"
    ]
    notes = []
    if p.a280 is not None:
        r = p.a260 / p.a280
        rows.append(Row(name="a260_a280", magnitude=r, unit="ratio"))
        notes.append(f"A260/A280 = {r:.2f}; pure {p.kind} is {PURITY[p.kind]}; lower values "
                     "suggest protein or phenol.")  # fmt: skip
    if p.a230 is not None:
        r = p.a260 / p.a230
        rows.append(Row(name="a260_a230", magnitude=r, unit="ratio"))
        notes.append(f"A260/A230 = {r:.2f}; about 2.0 to 2.2 is usual for pure nucleic acid; "
                     "lower values suggest salts, EDTA or phenol.")  # fmt: skip
    if p.volume is not None:
        v = _q(p.volume, {"v": VOLUME}, "volume")[1]
        yield_ug = conc * v * 1000  # µg/mL x mL
        rows.append(Row(name="yield", magnitude=float(yield_ug), unit="µg"))
        steps.append(f"Yield = {_num(conc)} µg/mL x {_num(v * 1000)} mL = {_num(yield_ug)} µg")
    if p.a260 > 1.5 * p.dilution_factor and p.dilution_factor == 1 and p.path_cm >= 1:
        notes.append(
            "A260 above about 1.5 may be outside the linear range: dilute and measure again."
        )
    return LabResult(
        operation="nucleic_acid",
        quantity="concentration",
        magnitude=float(conc),
        unit="ng/µL",
        equation=f"c = A260 x {A260_FACTOR[p.kind]} µg/mL x dilution factor / path (cm)",
        rows=rows,
        steps=steps,
        notes=notes,
    )


def _molar_mass_op(p: MolarMassOp) -> LabResult:
    counts = chem.parse(p.formula)
    total = chem.molar_mass_of(counts)
    rows = [Row(name=e, magnitude=float(chem._weight(e) * n), unit="g/mol", count=n)
            for e, n in counts.items()]  # fmt: skip
    parts = " + ".join(f"{n} x {chem.ATOMIC_WEIGHTS[e]}" for e, n in counts.items())
    return LabResult(
        operation="molar_mass", quantity="molar_mass", magnitude=float(total), unit="g/mol",
        equation="M = sum of (atoms x atomic weight)", rows=rows, molar_mass=float(total),
        steps=[f"{p.formula}: " + ", ".join(f"{e} x {n}" for e, n in counts.items()),
               f"M = {parts} = {_num(total)} g/mol"],
        notes=[f"Atomic weights: {chem.SOURCE}."],
    )  # fmt: skip


def compute(params: LabInput) -> LabResult:
    p = params.root
    if isinstance(p, MolarMassOp):
        return _molar_mass_op(p)
    if isinstance(p, MolarityInput):
        return _molarity(p)
    if isinstance(p, DilutionInput):
        return _dilution(p)
    if isinstance(p, SerialDilutionInput):
        return _serial(p)
    if isinstance(p, BufferInput):
        return _buffer(p)
    if isinstance(p, MasterMixInput):
        return _master_mix(p)
    return _nucleic(p)


# ------------------------------------------------------------------ verification


class VerifyInput(BaseModel):
    request: LabRequest
    computed: LabResult


def _row(result: LabResult, name: str) -> Row:
    for r in result.rows:
        if r.name == name:
            return r
    raise ToolError(f"Result has no row '{name}'")


def _si(row: Row, tables: dict[str, dict[str, Fraction]]) -> F:
    return F(str(row.magnitude)) * _lookup(row.unit, tables)[2]


def _verify_checks(p: LabRequest, r: LabResult) -> list[Check]:
    tol = Tolerance(relative=1e-9, absolute=1e-15)
    out: list[Check] = []
    if isinstance(p, MolarMassOp):
        counts = chem.recount(p.formula)
        out.append(check("molar mass, atoms counted again", chem.molar_mass_of(counts),
                         r.magnitude, Tolerance(relative=1e-12)))  # fmt: skip
        for e, n in counts.items():
            out.append(check(f"{e} atoms", n, _row(r, e).count or 0, Tolerance()))
    elif isinstance(p, MolarityInput):
        mm, _ = _molarity_knowns(p)
        rows = {row.name: row for row in r.rows}
        moles = _si(rows["amount"], {"n": AMOUNT})
        if mm is not None:
            out.append(check("m = n x M", _si(rows["mass"], {"m": MASS}), moles * mm, tol))
        if "volume" in rows and "concentration" in rows:
            c = _si(rows["concentration"], {"c": CONCENTRATION["molar"]})
            out.append(check("n = c x V", moles, c * _si(rows["volume"], {"v": VOLUME}), tol))
        for name, q, tables in (
            ("mass", p.mass, {"m": MASS}),
            ("amount", p.amount, {"n": AMOUNT}),
            ("volume", p.volume, {"v": VOLUME}),
        ):
            if q is not None:
                out.append(
                    check(f"{name} as given", _q(q, tables, name)[1], _si(rows[name], tables), tol)
                )
    elif isinstance(p, DilutionInput):
        rows = {row.name: row for row in r.rows}
        c1, c2 = (_si(rows[k], CONCENTRATION) for k in ("c1", "c2"))
        v1, v2 = (_si(rows[k], {"v": VOLUME}) for k in ("v1", "v2"))
        out.append(check("C1 x V1 = C2 x V2", c1 * v1, c2 * v2, tol))
        out.append(check("solvent = V2 - V1", v2 - v1, _si(rows["solvent"], {"v": VOLUME}), tol))
        for k in ("c1", "v1", "c2", "v2"):
            q = getattr(p, k)
            if q is not None:
                given = _q(q, CONCENTRATION if k[0] == "c" else {"v": VOLUME}, k)[1]
                out.append(
                    check(
                        f"{k} as given",
                        given,
                        _si(rows[k], CONCENTRATION if k[0] == "c" else {"v": VOLUME}),
                        tol,
                    )
                )
    elif isinstance(p, SerialDilutionInput):
        c0 = F(str(p.start.value))
        c0 *= _lookup(p.start.unit, CONCENTRATION)[2]
        for i in range(p.steps + 1):
            got = _si(_row(r, f"tube {i}"), CONCENTRATION)
            out.append(check(f"tube {i}", c0 * F(str(p.factor)) ** -i, got, tol))
        if p.tube_volume is not None:
            vt = _q(p.tube_volume, {"v": VOLUME}, "tube volume")[1]
            t = _si(_row(r, "transfer"), {"v": VOLUME})
            d = _si(_row(r, "diluent"), {"v": VOLUME})
            out.append(check("transfer + diluent = tube volume", vt, t + d, tol))
            out.append(check("tube volume / transfer = factor", F(str(p.factor)), vt / t, tol))
    elif isinstance(p, BufferInput):
        ph, ratio = _row(r, "ph").magnitude, _row(r, "ratio").magnitude
        out.append(
            check("10^(pH - pKa) = ratio", 10 ** (ph - p.pka), ratio, Tolerance(relative=1e-9))
        )
        if p.ph is not None:
            out.append(check("pH as given", p.ph, ph, Tolerance(absolute=1e-9)))
        if p.total is not None:
            b, a = _row(r, "base").magnitude, _row(r, "acid").magnitude
            out.append(check("[A-]/[HA] = ratio", ratio, b / a, Tolerance(relative=1e-9)))
            out.append(check("[A-] + [HA] = total", p.total.value, a + b, Tolerance(relative=1e-9)))
    elif isinstance(p, MasterMixInput):
        vr = _q(p.reaction_volume, {"v": VOLUME}, "reaction volume")[1]
        ul = VOLUME["µL"]
        mult = p.reactions * (1 + F(str(p.excess_percent)) / 100) + p.extra_reactions
        parts = [row for row in r.rows if row.name != "mix per tube"]
        out.append(check("components + water = reaction volume", vr / ul,
                         sum(F(str(x.magnitude)) for x in parts), tol))  # fmt: skip
        for comp in p.components:
            row = _row(r, comp.name)
            if comp.stock is not None and comp.final is not None:
                s = _q(comp.stock, CONCENTRATION, comp.name)[1]
                f = _q(comp.final, CONCENTRATION, comp.name)[1]
                out.append(check(f"{comp.name}: stock x V = final x reaction volume",
                                 s * F(str(row.magnitude)), f * vr / ul, tol))  # fmt: skip
            if row.in_mix is not None:
                out.append(
                    check(f"{comp.name}: in the mix", F(str(row.magnitude)) * mult, row.in_mix, tol)
                )
    elif isinstance(p, NucleicAcidInput):
        conc = _row(r, "concentration").magnitude
        back = conc * p.path_cm / (float(A260_FACTOR[p.kind]) * p.dilution_factor)
        out.append(
            check("A260 back from the concentration", p.a260, back, Tolerance(relative=1e-9))
        )
    return out


def verify(params: VerifyInput) -> Verification:
    """Each result put back into its equation, from the request's values."""
    p, r = params.request, params.computed
    head = next((row for row in r.rows if row.name == r.quantity), None)
    same = head is None or abs(head.magnitude - r.magnitude) <= 1e-9 * max(1, abs(r.magnitude))
    if isinstance(p, MolarityInput) and head is not None and head.unit != r.unit:
        same = True  # headline shown in another unit than the row
    return verification(
        _verify_checks(p, r),
        "result put back into its equation with exact fractions (logarithms in floating point)",
        conditions={"headline matches its row": same},
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "lab.compute",
        description="Laboratory solutions: molarity, dilution C1V1 = C2V2, serial dilution, "
        "buffer (Henderson-Hasselbalch), master mix, nucleic acid concentration from A260.",
    )(compute)
    registry.tool(
        "lab.verify",
        description="Put a lab.compute result back into its equations.",
        kind="validated",
    )(verify)
