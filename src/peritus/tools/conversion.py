"""Unit conversion with Pint: lengths, volumes, masses, speeds, temperatures, energy,
power, pressure, data sizes, fuel and electricity consumption, cooking measures.

The model never writes a unit expression for Pint. It copies the unit as written; the
unit must be one of `CATALOG` (a name, a symbol or a word in French, German, Italian or
English), and only the catalog's own Pint expression reaches Pint. Pint computes with
exact fractions (`non_int_type=Fraction`).

`units.verify` recomputes every result from the catalog's own exact factors (legal
definitions: 1 inch = 0.0254 m, 1 lb = 0.45359237 kg, 1 US gallon = 231 in³...), without
Pint, so a wrong Pint definition or a wrong catalog entry fails the check.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from peritus.errors import ToolError
from peritus.tools.registry import ToolRegistry
from peritus.verify import Tolerance, Verification, check, verification

Category = Literal[
    "length", "area", "volume", "mass", "time", "speed", "temperature", "energy", "power",
    "pressure", "data", "fuel", "electricity",
]  # fmt: skip


@dataclass(frozen=True)
class Unit:
    key: str
    category: str
    pint: str  # expression given to Pint, never built from the request
    factor: Fraction  # exact size in the category's base unit (see BASE)
    inverse: bool = False  # distance per volume or energy (km/L): the reciprocal of the base
    aliases: tuple[str, ...] = ()


# Base unit of each category (the factor 1). Fuel: volume per distance (m³/m); electricity:
# energy per distance (J/m). Temperatures are converted by formula (`_to_kelvin`).
BASE = {
    "length": "m", "area": "m2", "volume": "m3", "mass": "kg", "time": "s", "speed": "m/s",
    "temperature": "K", "energy": "J", "power": "W", "pressure": "Pa", "data": "B",
    "fuel": "m3/m", "electricity": "J/m",
}  # fmt: skip

F = Fraction
INCH = F("0.0254")
FOOT = 12 * INCH
MILE = 5280 * FOOT  # 1609.344 m
POUND = F("0.45359237")
US_GALLON = 231 * INCH**3  # 3.785411784 L
UK_GALLON = F("0.00454609")
LITRE = F(1, 1000)
KWH = F(3_600_000)
G0 = F("9.80665")


def _u(
    key: str,
    cat: str,
    pint: str,
    factor: Fraction | int | str,
    *aliases: str,
    inverse: bool = False,
) -> Unit:
    return Unit(key, cat, pint, F(factor), inverse, aliases)


CATALOG: tuple[Unit, ...] = (
    # length
    _u("m", "length", "meter", 1, "mètre", "mètres", "metre", "metres", "meter", "meters",
       "metro", "metri"),
    _u("km", "length", "kilometer", 1000, "kilomètre", "kilomètres", "kilometre", "kilometres",
       "kilometer", "kilometers", "chilometro", "chilometri"),
    _u("cm", "length", "centimeter", F(1, 100), "centimètre", "centimètres", "centimeter",
       "centimeters", "Zentimeter", "centimetro", "centimetri"),
    _u("mm", "length", "millimeter", F(1, 1000), "millimètre", "millimètres", "millimeter",
       "millimeters", "Millimeter", "millimetro", "millimetri"),
    _u("mi", "length", "mile", MILE, "mile", "miles", "Meile", "Meilen", "miglio", "miglia"),
    _u("yd", "length", "yard", 3 * FOOT, "yard", "yards", "iarda", "iarde"),
    _u("ft", "length", "foot", FOOT, "foot", "feet", "pied", "pieds", "Fuss", "Fuß", "piede",
       "piedi"),
    _u("in", "length", "inch", INCH, "inch", "inches", "pouce", "pouces", "Zoll", "pollice",
       "pollici", '"'),
    _u("nmi", "length", "nautical_mile", 1852, "nautical mile", "nautical miles",
       "mille marin", "milles marins", "Seemeile", "Seemeilen", "miglio nautico",
       "miglia nautiche"),
    # area
    _u("m2", "area", "meter**2", 1, "sqm", "mètre carré", "mètres carrés", "Quadratmeter",
       "metro quadrato", "metri quadrati", "square meter", "square meters", "square metre",
       "square metres"),
    _u("km2", "area", "kilometer**2", 10**6, "kilomètre carré", "kilomètres carrés",
       "Quadratkilometer", "chilometro quadrato", "chilometri quadrati", "square kilometer",
       "square kilometers"),
    _u("cm2", "area", "centimeter**2", F(1, 10**4), "centimètre carré", "centimètres carrés",
       "Quadratzentimeter", "centimetro quadrato", "centimetri quadrati"),
    _u("ha", "area", "hectare", 10**4, "hectare", "hectares", "Hektar", "ettaro", "ettari"),
    _u("a", "area", "are", 100, "are", "ares", "Ar", "ara"),
    _u("acre", "area", "intl_acre", 4840 * (3 * FOOT) ** 2, "acres", "Acre", "acro", "acri"),
    _u("ft2", "area", "foot**2", FOOT**2, "sq ft", "sqft", "square foot", "square feet",
       "pied carré", "pieds carrés", "Quadratfuss", "piede quadrato", "piedi quadrati"),
    # volume
    _u("m3", "volume", "meter**3", 1, "mètre cube", "mètres cubes", "Kubikmeter",
       "metro cubo", "metri cubi", "cubic meter", "cubic meters", "cubic metre"),
    _u("L", "volume", "liter", LITRE, "l", "litre", "litres", "liter", "liters", "Liter",
       "litro", "litri", "lt"),
    _u("dL", "volume", "deciliter", LITRE / 10, "dl", "décilitre", "décilitres", "Deziliter",
       "decilitro", "decilitri"),
    _u("cL", "volume", "centiliter", LITRE / 100, "cl", "centilitre", "centilitres",
       "Zentiliter", "centilitro", "centilitri"),
    _u("mL", "volume", "milliliter", LITRE / 1000, "ml", "millilitre", "millilitres",
       "Milliliter", "millilitro", "millilitri", "cm3", "ccm"),
    _u("gal_us", "volume", "gallon", US_GALLON, "gal", "gallon", "gallons", "US gallon",
       "US gallons", "gallon US", "gallons US", "Gallone", "Gallonen", "gallone", "galloni",
       "US Gallone", "US Gallonen", "gallon américain", "gallons américains", "gallone USA",
       "galloni USA", "gallone americano", "galloni americani"),
    _u("gal_uk", "volume", "imperial_gallon", UK_GALLON, "imperial gallon",
       "imperial gallons", "UK gallon", "UK gallons", "gallon impérial", "gallons impériaux",
       "britische Gallone", "gallone imperiale"),
    _u("fl_oz", "volume", "fluid_ounce", US_GALLON / 128, "fl oz", "fl. oz.", "fluid ounce",
       "fluid ounces", "once liquide", "onces liquides", "Flüssigunze", "oncia liquida"),
    _u("cup", "volume", "cup", US_GALLON / 16, "cups", "US cup", "tasse", "tasses", "Tasse",
       "Tassen", "tazza", "tazze", "Cup"),
    _u("tbsp", "volume", "metric_tablespoon", LITRE * F(15, 1000), "c. à soupe",
       "c.à.s.", "càs", "cuillère à soupe", "cuillères à soupe", "EL", "Esslöffel",
       "cucchiaio", "cucchiai", "tablespoon", "tablespoons", "Tbsp"),
    _u("tsp", "volume", "metric_teaspoon", LITRE * F(5, 1000), "c. à café", "c.à.c.", "càc",
       "cuillère à café", "cuillères à café", "TL", "Teelöffel", "cucchiaino", "cucchiaini",
       "teaspoon", "teaspoons"),
    _u("tbsp_us", "volume", "tablespoon", US_GALLON / 256, "US tablespoon", "US tbsp"),
    _u("tsp_us", "volume", "teaspoon", US_GALLON / 768, "US teaspoon", "US tsp"),
    # mass
    _u("kg", "mass", "kilogram", 1, "kilo", "kilos", "kilogramme", "kilogrammes", "kilogram",
       "kilograms", "Kilogramm", "chilogrammo", "chilogrammi", "chili"),
    _u("g", "mass", "gram", F(1, 1000), "gr", "gramme", "grammes", "gram", "grams", "Gramm",
       "grammo", "grammi"),
    _u("mg", "mass", "milligram", F(1, 10**6), "milligramme", "milligrammes", "milligram",
       "milligrams", "Milligramm", "milligrammo", "milligrammi"),
    _u("t", "mass", "metric_ton", 1000, "tonne", "tonnes", "Tonne", "Tonnen", "tonnellata",
       "tonnellate", "metric ton", "metric tons"),
    _u("lb", "mass", "pound", POUND, "lbs", "pound", "pounds", "livre", "livres", "Pfund",
       "libbra", "libbre"),
    _u("oz", "mass", "ounce", POUND / 16, "ounce", "ounces", "once", "onces", "Unze", "Unzen",
       "oncia"),
    # time
    _u("s", "time", "second", 1, "sec", "seconde", "secondes", "second", "seconds", "Sekunde",
       "Sekunden", "secondo", "secondi"),
    _u("min", "time", "minute", 60, "minute", "minutes", "Minute", "Minuten", "minuto",
       "minuti"),
    _u("h", "time", "hour", 3600, "heure", "heures", "hour", "hours", "Stunde", "Stunden",
       "Std", "ora", "ore", "hr", "hrs"),
    _u("d", "time", "day", 86400, "jour", "jours", "day", "days", "Tag", "Tage", "giorno",
       "giorni"),
    _u("wk", "time", "week", 604800, "semaine", "semaines", "week", "weeks", "Woche",
       "Wochen", "settimana", "settimane"),
    # speed
    _u("m/s", "speed", "meter/second", 1, "mps"),
    _u("km/h", "speed", "kilometer/hour", F(5, 18), "kmh", "kph", "km/std", "km/ora"),
    _u("mph", "speed", "mile/hour", MILE / 3600, "mi/h", "miles per hour", "miles par heure",
       "Meilen pro Stunde", "miglia orarie"),
    _u("kn", "speed", "knot", F(1852, 3600), "kt", "knot", "knots", "nœud", "nœuds", "noeud",
       "noeuds", "Knoten", "nodo", "nodi"),
    # temperature (factor unused: converted by formula)
    _u("°C", "temperature", "degree_Celsius", 1, "C", "degC", "Celsius", "degré Celsius",
       "degrés Celsius", "degrés", "Grad", "Grad Celsius", "gradi", "gradi Celsius", "°"),
    _u("°F", "temperature", "degree_Fahrenheit", 1, "F", "degF", "Fahrenheit",
       "degrés Fahrenheit", "Grad Fahrenheit", "gradi Fahrenheit"),
    _u("K", "temperature", "kelvin", 1, "kelvin", "Kelvin"),
    # energy
    _u("J", "energy", "joule", 1, "joule", "joules", "Joule"),
    _u("kJ", "energy", "kilojoule", 1000, "kilojoule", "kilojoules", "Kilojoule"),
    _u("MJ", "energy", "megajoule", 10**6, "mégajoule", "mégajoules", "megajoule",
       "Megajoule"),
    _u("Wh", "energy", "watt_hour", 3600, "wattheure", "wattheures", "Wattstunde",
       "Wattstunden", "wattora"),
    _u("kWh", "energy", "kilowatt_hour", KWH, "kwh", "kilowattheure", "kilowattheures",
       "Kilowattstunde", "Kilowattstunden", "chilowattora", "kilowatt-hour", "kilowatt hours"),
    _u("MWh", "energy", "megawatt_hour", 1000 * KWH, "mégawattheure", "Megawattstunde",
       "megawattora"),
    _u("cal", "energy", "calorie", F("4.184"), "calorie", "calories", "Kalorie", "Kalorien",
       "caloria", "calorie"),
    _u("kcal", "energy", "kilocalorie", 4184, "Cal", "kilocalorie", "kilocalories",
       "Kilokalorie", "Kilokalorien", "chilocaloria", "chilocalorie"),
    _u("BTU", "energy", "Btu", F("1055.056"), "Btu", "btu"),
    # power
    _u("W", "power", "watt", 1, "watt", "watts", "Watt"),
    _u("kW", "power", "kilowatt", 1000, "kw", "kilowatt", "kilowatts", "Kilowatt"),
    _u("MW", "power", "megawatt", 10**6, "mégawatt", "Megawatt", "megawatt"),
    _u("hp", "power", "horsepower", 550 * FOOT * POUND * G0, "horsepower", "HP", "bhp"),
    _u("PS", "power", "metric_horsepower", 75 * G0, "CV", "ch", "cheval", "chevaux",
       "cheval-vapeur", "chevaux-vapeur", "Pferdestärke", "Pferdestärken", "cavallo",
       "cavalli", "cavallo vapore", "cavalli vapore"),
    # pressure
    _u("Pa", "pressure", "pascal", 1, "pascal", "Pascal"),
    _u("hPa", "pressure", "hectopascal", 100, "hectopascal", "Hektopascal", "ettopascal"),
    _u("kPa", "pressure", "kilopascal", 1000, "kilopascal", "Kilopascal"),
    _u("bar", "pressure", "bar", 10**5, "bars", "Bar"),
    _u("mbar", "pressure", "millibar", 100, "millibar", "Millibar"),
    _u("psi", "pressure", "psi", POUND * G0 / INCH**2, "PSI", "lb/in2"),
    _u("atm", "pressure", "atmosphere", 101325, "atmosphère", "atmosphères", "atmosphere",
       "Atmosphäre", "atmosfera", "atmosfere"),
    # data
    _u("B", "data", "byte", 1, "byte", "bytes", "octet", "octets", "Byte", "o"),
    _u("kB", "data", "kilobyte", 1000, "KB", "ko", "Ko", "kilobyte", "kilooctet"),
    _u("MB", "data", "megabyte", 10**6, "Mo", "megabyte", "mégaoctet", "mégaoctets"),
    _u("GB", "data", "gigabyte", 10**9, "Go", "gigabyte", "gigaoctet", "gigaoctets"),
    _u("TB", "data", "terabyte", 10**12, "To", "terabyte", "téraoctet", "téraoctets"),
    _u("KiB", "data", "kibibyte", 1024),
    _u("MiB", "data", "mebibyte", 1024**2),
    _u("GiB", "data", "gibibyte", 1024**3),
    _u("TiB", "data", "tebibyte", 1024**4),
    # fuel consumption (base: volume per distance)
    _u("L/100km", "fuel", "liter/hundred_km", LITRE / 100_000, "l/100km", "l/100 km",
       "L/100 km", "litres aux 100 km", "litres/100 km", "Liter pro 100 km", "Liter/100 km",
       "litri per 100 km", "litri/100 km"),
    _u("km/L", "fuel", "kilometer/liter", 1000 / LITRE, "km/l", "km par litre",
       "km pro Liter", "km al litro", "km/litro", inverse=True),
    _u("mpg_us", "fuel", "mile/gallon", MILE / US_GALLON, "mpg", "MPG", "mpg US",
       "miles per gallon", inverse=True),
    _u("mpg_uk", "fuel", "mile/imperial_gallon", MILE / UK_GALLON, "mpg UK", "mpg (UK)",
       "imperial mpg", inverse=True),
    # electricity consumption (base: energy per distance)
    _u("kWh/100km", "electricity", "kilowatt_hour/hundred_km", KWH / 100_000, "kwh/100km",
       "kWh/100 km", "kWh aux 100 km", "kWh pro 100 km", "kWh per 100 km"),
    _u("Wh/km", "electricity", "watt_hour/kilometer", F(3600, 1000), "wh/km"),
    _u("km/kWh", "electricity", "kilometer/kilowatt_hour", 1000 / KWH, "km/kwh",
       inverse=True),
    _u("mi/kWh", "electricity", "mile/kilowatt_hour", MILE / KWH, "mi/kwh",
       "miles per kWh", inverse=True),
)  # fmt: skip


def _norm(text: str) -> str:
    t = text.strip().replace("²", "2").replace("³", "3").replace("^", "").replace("µ", "u")
    t = re.sub(r"\s+", " ", t)
    return re.sub(r"\s*/\s*", "/", t)


@functools.cache
def _lookup() -> tuple[dict[str, Unit], dict[str, Unit]]:
    exact: dict[str, Unit] = {}
    lower: dict[str, Unit | None] = {}
    for u in CATALOG:
        for name in (u.key, *u.aliases):
            n = _norm(name)
            if exact.get(n, u) is not u:
                raise RuntimeError(f"unit name {name!r} is used twice")  # pragma: no cover
            exact[n] = u
            if len(n) >= 4 and not n.isupper():  # words only: a symbol's case matters (mW, MW)
                lo = n.lower()
                lower[lo] = u if lower.get(lo, u) is u else None
    for compact in list(exact):  # "l/100km" also matches "l / 100 km" written without spaces
        exact.setdefault(compact.replace(" ", ""), exact[compact])
    return exact, {k: v for k, v in lower.items() if v is not None}


def find_unit(text: str) -> Unit:
    """The catalog unit written as `text`. Symbols match as written (mW is not MW);
    words match in any case."""
    exact, lower = _lookup()
    n = _norm(text)
    found = exact.get(n) or exact.get(n.replace(" ", "")) or lower.get(n.lower())
    if found is None and "-" in n:  # "US-Gallonen", "pied-carré": a hyphen between words
        found = lower.get(n.replace("-", " ").lower())
    if found is None:
        raise ToolError(f"Unknown unit '{text}'. Known units: {', '.join(BY_KEY)}")
    return found


BY_KEY = {u.key: u for u in CATALOG}


@functools.cache
def registry() -> Any:
    """The Pint registry, with exact fractions and the units Pint lacks."""
    import pint

    ureg: Any = pint.UnitRegistry(non_int_type=Fraction)
    ureg.define("hundred_km = 100 * kilometer")
    # Pint 0.25 (Python 3.11) reads "acre" as the US survey acre, 0.26 as the international one
    ureg.define("intl_acre = 4840 * yard ** 2")
    ureg.define("metric_tablespoon = 15 * milliliter")
    ureg.define("metric_teaspoon = 5 * milliliter")
    return ureg


def _pint_convert(value: Fraction, src: Unit, dst: Unit) -> Fraction:
    ureg = registry()
    q = ureg.Quantity(value, src.pint)
    if src.inverse != dst.inverse:
        if value == 0:
            raise ToolError("0 cannot be converted to a reciprocal unit")
        q = 1 / q
    out = q.to(dst.pint).magnitude
    return out if isinstance(out, Fraction) else Fraction(out)


# ------------------------------------------------------------------------- models


class Amount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: float = Field(description="The number as written.")
    unit: str = Field(min_length=1, max_length=30, description="The unit as written.")


class Ingredient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    value: float = Field(ge=0, description="Quantity in the original recipe.")
    unit: str | None = Field(
        default=None, max_length=30, description="Unit as written; None for pieces (3 eggs)."
    )


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConvertOp(_Input):
    """A value from one unit to another."""

    operation: Literal["convert"]
    value: float = Field(description="The number to convert.")
    from_unit: str = Field(min_length=1, max_length=30, description="Its unit, as written.")
    to_unit: str = Field(min_length=1, max_length=30, description="The unit asked for.")


class EnergyOp(_Input):
    """Energy (kWh) and cost of a device from its power and running time."""

    operation: Literal["energy_use"]
    power: Amount = Field(description="Power of the device, e.g. 2 kW or 60 W.")
    hours_per_day: float = Field(gt=0, le=24, description="Hours of use per day.")
    days: float = Field(default=1, gt=0, le=3660, description="Number of days.")
    price_per_kwh: float | None = Field(
        default=None, ge=0, le=10, description="Electricity price in CHF per kWh."
    )


class RecipeOp(_Input):
    """A recipe scaled to another number of servings."""

    operation: Literal["recipe"]
    ingredients: list[Ingredient] = Field(min_length=1, max_length=40)
    servings: float = Field(gt=0, le=1000, description="Servings of the original recipe.")
    target_servings: float = Field(gt=0, le=1000, description="Servings wanted.")
    metric: bool = Field(
        default=False, description="Also give cups, US spoons, ounces and pounds in mL and g."
    )


ConvertRequest = Annotated[ConvertOp | EnergyOp | RecipeOp, Field(discriminator="operation")]


class ConvertInput(RootModel[ConvertRequest]):
    """One conversion, selected by `operation`."""


class ScaledIngredient(BaseModel):
    name: str
    value: float
    unit: str | None
    scaled: float = Field(description="Quantity for the servings wanted.")
    scaled_unit: str | None
    metric: float | None = Field(default=None, description="Scaled quantity in mL or g.")
    metric_unit: str | None = None


class ConvertResult(BaseModel):
    operation: str
    category: str | None = None
    magnitude: float | None = Field(default=None, description="convert: the converted value.")
    unit: str | None = Field(default=None, description="convert: unit of `magnitude`.")
    value: float | None = None
    from_unit: str | None = None
    exact: str | None = Field(default=None, description="convert: exact fraction, if short.")
    energy_kwh: float | None = Field(default=None, description="energy_use: total energy.")
    kwh_per_day: float | None = None
    cost: float | None = Field(default=None, description="energy_use: cost in CHF.")
    factor: float | None = Field(default=None, description="recipe: target / original servings.")
    ingredients: list[ScaledIngredient] = Field(default_factory=list)
    display: str
    assumptions: list[str]
    steps: list[str]


def _num(x: Fraction | float) -> str:
    text = f"{float(x):.10g}"
    return text if "e" not in text else f"{float(x):.6g}"


def _exact_text(x: Fraction) -> str | None:
    if x.denominator == 1:
        return str(x.numerator)
    text = f"{x.numerator}/{x.denominator}"
    return text if len(text) <= 24 else None


_ASSUME = {
    "cup": "1 cup = 1 US cup = 236.5882365 mL.",
    "tbsp": "1 tablespoon (c. à soupe, EL) = 15 mL, a US tablespoon is 14.79 mL.",
    "tsp": "1 teaspoon (c. à café, TL) = 5 mL, a US teaspoon is 4.93 mL.",
    "gal_us": "1 gallon = 1 US gallon = 3.785411784 L.",
    "mpg_us": "mpg = miles per US gallon.",
    "hp": "hp = mechanical horsepower (745.7 W), PS/CV = metric horsepower (735.5 W).",
    "PS": "PS/CV = metric horsepower (735.49875 W).",
    "BTU": "1 BTU = 1055.056 J (ISO 31-4).",
    "cal": "1 cal = 4.184 J (thermochemical), food 'calories' are kcal.",
    "kcal": "1 kcal = 4.184 kJ (thermochemical).",
}


def _convert(p: ConvertOp) -> ConvertResult:
    src, dst = find_unit(p.from_unit), find_unit(p.to_unit)
    if src.category != dst.category:
        raise ToolError(f"Cannot convert {src.category} ({src.key}) to {dst.category} ({dst.key})")
    value = Fraction(str(p.value))
    if src.category != "temperature" and value < 0:
        raise ToolError("A negative quantity cannot be converted")
    result = _pint_convert(value, src, dst)
    steps = [f"{_num(value)} {src.key} = {_num(result)} {dst.key}"]
    if src.inverse != dst.inverse:
        steps.insert(0, f"{src.key} and {dst.key} are reciprocal: the value is inverted")
    assumptions = [_ASSUME[u.key] for u in (src, dst) if u.key in _ASSUME]
    assumptions = list(dict.fromkeys(assumptions))
    return ConvertResult(
        operation="convert",
        category=src.category,
        magnitude=float(result),
        unit=dst.key,
        value=p.value,
        from_unit=src.key,
        exact=_exact_text(result),
        display=f"Converted: {_num(value)} {src.key} = {_num(result)} {dst.key}",
        assumptions=assumptions,
        steps=steps,
    )


def _energy(p: EnergyOp) -> ConvertResult:
    unit = find_unit(p.power.unit)
    if unit.category != "power":
        raise ToolError(f"'{p.power.unit}' is not a unit of power (W, kW)")
    ureg = registry()
    kw = ureg.Quantity(Fraction(str(p.power.value)), unit.pint).to("kilowatt").magnitude
    hours, days = Fraction(str(p.hours_per_day)), Fraction(str(p.days))
    per_day = Fraction(kw) * hours
    total = per_day * days
    steps = [] if unit.key == "kW" else [f"{_num(p.power.value)} {unit.key} = {_num(kw)} kW"]
    steps += [
        f"{_num(kw)} kW × {_num(hours)} h = {_num(per_day)} kWh per day",
        f"{_num(per_day)} kWh × {_num(days)} days = {_num(total)} kWh",
    ]
    cost = None
    if p.price_per_kwh is not None:
        cost = total * Fraction(str(p.price_per_kwh))
        steps.append(f"{_num(total)} kWh × CHF {_num(p.price_per_kwh)} = CHF {float(cost):.2f}")
    assumptions = ["The device draws its full power the whole time it runs."]
    if unit.key in _ASSUME:
        assumptions.append(_ASSUME[unit.key])
    display = f"{_num(total)} kWh" + (f", CHF {float(cost):.2f}" if cost is not None else "")
    return ConvertResult(
        operation="energy_use",
        category="energy",
        energy_kwh=float(total),
        kwh_per_day=float(per_day),
        cost=None if cost is None else float(cost),
        display=display,
        assumptions=assumptions,
        steps=steps,
    )


_TO_METRIC = {"volume": "mL", "mass": "g"}


def _recipe(p: RecipeOp) -> ConvertResult:
    factor = Fraction(str(p.target_servings)) / Fraction(str(p.servings))
    out: list[ScaledIngredient] = []
    assumptions: list[str] = []
    for ing in p.ingredients:
        scaled = Fraction(str(ing.value)) * factor
        unit = find_unit(ing.unit) if ing.unit else None
        if unit and unit.category not in ("volume", "mass"):
            raise ToolError(f"{ing.name}: '{ing.unit}' is not a quantity to scale")
        metric = metric_unit = None
        if p.metric and unit and unit.key not in ("mL", "g", "L", "kg", "dL", "cL", "mg"):
            metric_unit = _TO_METRIC[unit.category]
            metric = float(_pint_convert(scaled, unit, BY_KEY[metric_unit]))
            if unit.key in _ASSUME:
                assumptions.append(_ASSUME[unit.key])
        out.append(
            ScaledIngredient(
                name=ing.name,
                value=ing.value,
                unit=unit.key if unit else None,
                scaled=float(scaled),
                scaled_unit=unit.key if unit else None,
                metric=metric,
                metric_unit=metric_unit,
            )
        )
    assumptions.append("Quantities are scaled in proportion, cooking times are not.")
    shown = ", ".join(f"{i.name} {_num(i.scaled)}{' ' + i.unit if i.unit else ''}" for i in out)
    return ConvertResult(
        operation="recipe",
        factor=float(factor),
        ingredients=out,
        display=f"For {_num(p.target_servings)} servings: {shown}",
        assumptions=list(dict.fromkeys(assumptions)),
        steps=[f"factor = {_num(p.target_servings)} / {_num(p.servings)} = {_num(factor)}"],
    )


def convert(params: ConvertInput) -> ConvertResult:
    p = params.root
    if isinstance(p, ConvertOp):
        return _convert(p)
    if isinstance(p, EnergyOp):
        return _energy(p)
    return _recipe(p)


# ------------------------------------------------------------------------- verify


def _to_kelvin(value: Fraction, key: str) -> Fraction:
    if key == "°C":
        return value + F("273.15")
    if key == "°F":
        return (value + F("459.67")) * F(5, 9)
    return value


def _from_kelvin(kelvin: Fraction, key: str) -> Fraction:
    if key == "°C":
        return kelvin - F("273.15")
    if key == "°F":
        return kelvin * F(9, 5) - F("459.67")
    return kelvin


def exact_convert(value: Fraction, src: Unit, dst: Unit) -> Fraction:
    """The conversion from the catalog's own factors, without Pint."""
    if src.category == "temperature":
        return _from_kelvin(_to_kelvin(value, src.key), dst.key)
    base = 1 / (value * src.factor) if src.inverse else value * src.factor
    return 1 / (base * dst.factor) if dst.inverse else base / dst.factor


def _got(value: float | None) -> float:
    if value is None:
        raise ToolError("The result has no value to check")
    return value


class VerifyInput(BaseModel):
    request: ConvertInput
    computed: ConvertResult


def verify(params: VerifyInput) -> Verification:
    p, c = params.request.root, params.computed
    tol = Tolerance(relative=1e-9, absolute=1e-9)
    checks = []
    if isinstance(p, ConvertOp):
        src, dst = find_unit(p.from_unit), find_unit(p.to_unit)
        expected = exact_convert(Fraction(str(p.value)), src, dst)
        checks.append(
            check(f"{src.key} to {dst.key} from exact factors", expected, _got(c.magnitude), tol)
        )
    elif isinstance(p, EnergyOp):
        unit = find_unit(p.power.unit)
        kw = Fraction(str(p.power.value)) * unit.factor / 1000
        total = kw * Fraction(str(p.hours_per_day)) * Fraction(str(p.days))
        checks.append(check("kWh = kW × hours × days", total, _got(c.energy_kwh), tol))
        if p.price_per_kwh is not None:
            checks.append(
                check(
                    "cost = kWh × price", total * Fraction(str(p.price_per_kwh)), _got(c.cost), tol
                )
            )
    else:
        factor = Fraction(str(p.target_servings)) / Fraction(str(p.servings))
        for ing, got in zip(p.ingredients, c.ingredients, strict=True):
            want = Fraction(str(ing.value)) * factor
            checks.append(check(f"{ing.name} scaled", want, got.scaled, tol))
            if got.metric is not None and ing.unit:
                unit = find_unit(ing.unit)
                metric = exact_convert(want, unit, BY_KEY[got.metric_unit or ""])
                checks.append(check(f"{ing.name} in {got.metric_unit}", metric, got.metric, tol))
    return verification(checks, "recomputed from the catalog's exact factors, without Pint")


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "units.convert",
        description="Convert a value between units (length, area, volume, mass, speed, "
        "temperature, energy, power, pressure, data, fuel and electricity consumption, "
        "cooking measures) with Pint; energy and cost of a device; scale a recipe.",
    )(convert)
    registry.tool(
        "units.verify",
        description="Recompute a units.convert result from exact factors, without Pint.",
        kind="validated",
    )(verify)
