"""Chemistry primitive: molar mass of a chemical formula from standard atomic weights.

`ATOMIC_WEIGHTS` holds the IUPAC/CIAAW standard atomic weights in their abridged form
(five significant figures) or, for elements whose standard atomic weight is an interval
(H, C, N, O, ...), the conventional value. Elements without a standard atomic weight
(Tc, Pm, Po, ...) are refused rather than given a mass number.

Formulas are read by `parse` (elements, counts, parentheses, square brackets and hydrates
such as `CuSO4·5H2O`); `recount` counts the atoms again with a different method (innermost
groups expanded by text replacement) for the independent check.
"""

from __future__ import annotations

import re
from fractions import Fraction

from pydantic import BaseModel, ConfigDict, Field

from peritus.errors import ToolError
from peritus.tools.registry import ToolRegistry
from peritus.verify import Tolerance, Verification, check, verification

SOURCE = (
    "IUPAC/CIAAW standard atomic weights: abridged values (5 significant figures) or "
    "conventional values for elements with an interval (Prohaska et al., Pure Appl. Chem. "
    "94 (2022) 573-600)"
)

ATOMIC_WEIGHTS: dict[str, str] = {
    "H": "1.008", "He": "4.0026", "Li": "6.94", "Be": "9.0122", "B": "10.81",
    "C": "12.011", "N": "14.007", "O": "15.999", "F": "18.998", "Ne": "20.180",
    "Na": "22.990", "Mg": "24.305", "Al": "26.982", "Si": "28.085", "P": "30.974",
    "S": "32.06", "Cl": "35.45", "Ar": "39.95", "K": "39.098", "Ca": "40.078",
    "Sc": "44.956", "Ti": "47.867", "V": "50.942", "Cr": "51.996", "Mn": "54.938",
    "Fe": "55.845", "Co": "58.933", "Ni": "58.693", "Cu": "63.546", "Zn": "65.38",
    "Ga": "69.723", "Ge": "72.630", "As": "74.922", "Se": "78.971", "Br": "79.904",
    "Kr": "83.798", "Rb": "85.468", "Sr": "87.62", "Y": "88.906", "Zr": "91.224",
    "Nb": "92.906", "Mo": "95.95", "Ru": "101.07", "Rh": "102.91", "Pd": "106.42",
    "Ag": "107.87", "Cd": "112.41", "In": "114.82", "Sn": "118.71", "Sb": "121.76",
    "Te": "127.60", "I": "126.90", "Xe": "131.29", "Cs": "132.91", "Ba": "137.33",
    "La": "138.91", "Ce": "140.12", "Pr": "140.91", "Nd": "144.24", "Sm": "150.36",
    "Eu": "151.96", "Gd": "157.25", "Tb": "158.93", "Dy": "162.50", "Ho": "164.93",
    "Er": "167.26", "Tm": "168.93", "Yb": "173.05", "Lu": "174.97", "Hf": "178.49",
    "Ta": "180.95", "W": "183.84", "Re": "186.21", "Os": "190.23", "Ir": "192.22",
    "Pt": "195.08", "Au": "196.97", "Hg": "200.59", "Tl": "204.38", "Pb": "207.2",
    "Bi": "208.98", "Th": "232.04", "Pa": "231.04", "U": "238.03",
}  # fmt: skip
# Elements that exist but have no standard atomic weight (no stable isotope with a
# characteristic terrestrial composition).
NO_STANDARD_WEIGHT = {
    "Tc", "Pm", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Np", "Pu", "Am", "Cm", "Bk", "Cf",
    "Es", "Fm", "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds", "Rg", "Cn",
    "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
}  # fmt: skip

MAX_FORMULA = 100
MAX_COUNT = 10_000
_HYDRATE = re.compile(r"[·•∙⋅*.]")
_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_OPEN = {"(": ")", "[": "]", "{": "}"}


def _clean(formula: str) -> str:
    text = formula.translate(_SUBSCRIPTS).strip()
    text = re.sub(r"\s+", "", text)
    if not text:
        raise ToolError("Give a chemical formula, e.g. NaCl or CuSO4·5H2O")
    if len(text) > MAX_FORMULA:
        raise ToolError(f"Formula longer than {MAX_FORMULA} characters")
    if re.search(r"[+\-−^]|\d[+-]$", text):
        raise ToolError("Write the neutral formula without charges, e.g. SO4 rather than SO4^2-")
    return text


def _weight(element: str) -> Fraction:
    if element in ATOMIC_WEIGHTS:
        return Fraction(ATOMIC_WEIGHTS[element])
    if element in NO_STANDARD_WEIGHT:
        raise ToolError(f"{element} has no standard atomic weight (no stable isotope)")
    raise ToolError(f"Unknown element '{element}': symbols are case-sensitive (Co, not CO)")


class _Reader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.i = 0

    def number(self) -> int | None:
        m = re.match(r"\d+", self.text[self.i :])
        if not m:
            return None
        self.i += len(m[0])
        n = int(m[0])
        if n == 0 or n > MAX_COUNT:
            raise ToolError(f"Count {m[0]} is out of range (1 to {MAX_COUNT})")
        return n

    def group(self, close: str | None) -> dict[str, int]:
        counts: dict[str, int] = {}
        while self.i < len(self.text):
            c = self.text[self.i]
            if close is not None and c == close:
                self.i += 1
                return counts
            if c in _OPEN:
                self.i += 1
                inner = self.group(_OPEN[c])
                k = self.number() or 1
                for e, n in inner.items():
                    counts[e] = counts.get(e, 0) + n * k
            elif c.isupper():
                m = re.match(r"[A-Z][a-z]?", self.text[self.i :])
                assert m is not None
                element = m[0]
                self.i += len(element)
                _weight(element)
                k = self.number() or 1
                counts[element] = counts.get(element, 0) + k
            else:
                raise ToolError(f"Unexpected '{c}' in formula '{self.text}'")
            if any(n > MAX_COUNT for n in counts.values()):
                raise ToolError(f"More than {MAX_COUNT} atoms of one element")
        if close is not None:
            raise ToolError(f"Missing '{close}' in formula '{self.text}'")
        return counts


def parse(formula: str) -> dict[str, int]:
    """Atom counts of a formula: 'Ca(OH)2' -> {'Ca': 1, 'O': 2, 'H': 2}."""
    text = _clean(formula)
    total: dict[str, int] = {}
    for part in _HYDRATE.split(text):
        if not part:
            raise ToolError(f"Empty part in formula '{formula}'")
        m = re.match(r"(\d+)(?=[A-Z(\[{])", part)
        k = 1
        if m:
            k = int(m[1])
            part = part[len(m[1]) :]
            if k == 0 or k > MAX_COUNT:
                raise ToolError(f"Coefficient {m[1]} is out of range")
        reader = _Reader(part)
        for e, n in reader.group(None).items():
            total[e] = total.get(e, 0) + n * k
    if not total:
        raise ToolError(f"No element in formula '{formula}'")
    return total


def recount(formula: str) -> dict[str, int]:
    """Second, independent count: expand the innermost group as text until none is left."""
    text = _clean(formula)
    counts: dict[str, int] = {}
    for part in _HYDRATE.split(text):
        m = re.match(r"(\d+)(?=[A-Z(\[{])", part)
        k = int(m[1]) if m else 1
        part = part[len(m[1]) :] if m else part
        part = part.replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")
        group = re.compile(r"\(([A-Za-z0-9]*)\)(\d*)")
        while "(" in part:
            new = group.sub(
                lambda g: "".join(
                    f"{e}{int(n or 1) * int(g[2] or 1)}"
                    for e, n in re.findall(r"([A-Z][a-z]?)(\d*)", g[1])
                ),
                part,
            )
            if new == part:
                raise ToolError("Unbalanced parentheses")
            part = new
        for e, n in re.findall(r"([A-Z][a-z]?)(\d*)", part):
            counts[e] = counts.get(e, 0) + int(n or 1) * k
    return counts


def molar_mass_of(counts: dict[str, int]) -> Fraction:
    return sum((_weight(e) * n for e, n in counts.items()), Fraction(0))


class MolarMassInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    formula: str = Field(
        max_length=MAX_FORMULA, description="Chemical formula, e.g. NaCl, Ca(OH)2, CuSO4·5H2O."
    )


class Element(BaseModel):
    element: str
    count: int
    atomic_weight: float
    mass: float = Field(description="count x atomic weight, in g/mol.")
    mass_fraction: float = Field(description="Share of the molar mass (0 to 1).")


class MolarMassResult(BaseModel):
    formula: str
    molar_mass: float = Field(description="Molar mass in g/mol.")
    unit: str = "g/mol"
    elements: list[Element]
    source: str


def molar_mass(params: MolarMassInput) -> MolarMassResult:
    counts = parse(params.formula)
    total = molar_mass_of(counts)
    elements = [
        Element(
            element=e,
            count=n,
            atomic_weight=float(_weight(e)),
            mass=float(_weight(e) * n),
            mass_fraction=float(_weight(e) * n / total),
        )
        for e, n in counts.items()
    ]
    return MolarMassResult(
        formula=params.formula, molar_mass=float(total), elements=elements, source=SOURCE
    )


class MolarMassVerifyInput(BaseModel):
    request: MolarMassInput
    computed: MolarMassResult


def verify_molar_mass(params: MolarMassVerifyInput) -> Verification:
    counts = recount(params.request.formula)
    expected = molar_mass_of(counts)
    found = {e.element: e.count for e in params.computed.elements}
    return verification(
        [check("molar mass", expected, params.computed.molar_mass, Tolerance(relative=1e-12))],
        "atoms counted again by expanding groups as text, weights summed with fractions",
        conditions={"same atom counts": found == counts},
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "chem.molar_mass",
        description="Molar mass of a chemical formula (IUPAC standard atomic weights), with "
        "the atom counts and mass fractions.",
    )(molar_mass)
    registry.tool(
        "chem.verify_molar_mass",
        description="Count the atoms of a formula again and recompute its molar mass.",
        kind="validated",
    )(verify_molar_mass)
