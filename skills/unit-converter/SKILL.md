---
name: unit-converter
description: Unit conversion with exact factors - length, area, volume, mass, speed, temperature, energy (kWh, kcal), power (kW, hp, PS), pressure, data sizes, fuel consumption (L/100 km, km/L, mpg) and electric consumption (kWh/100 km), cooking measures (cups, spoons, ounces); energy use and cost of a device from its power and running time; recipes scaled to another number of servings. Use when a request asks to convert units, what a device consumes, or to adapt a recipe.
license: Apache-2.0
metadata:
  title: Unit Converter
  version: "0.1.0"
  category: math
  level: workflow
  keywords: "convertir conversion unités unité mètres pieds pouces miles litres gallons livres onces degrés Fahrenheit Celsius kWh consommation litres aux 100 km chevaux recette portions personnes tasse cuillère, umrechnen Umrechnung Einheit Einheiten Meter Fuss Zoll Meilen Liter Gallonen Pfund Unzen Grad Fahrenheit Celsius Kilowattstunden Verbrauch Liter pro 100 km PS Rezept Portionen Personen Tasse Esslöffel Teelöffel, convertire conversione unità metri piedi pollici miglia litri galloni libbre once gradi Fahrenheit Celsius chilowattora consumo litri per 100 km cavalli ricetta porzioni persone tazza cucchiaio, convert conversion units feet inches miles gallons pounds ounces Fahrenheit Celsius kWh fuel consumption mpg horsepower recipe servings cups tablespoons, appareil électrique consommation électrique radiateur chauffage frigo, Gerät Stromverbrauch Heizlüfter Heizung Kühlschrank, apparecchio consumo elettrico stufa riscaldamento frigorifero, appliance electricity use heater fridge"
---

# Unit Converter

Pint converts with exact fractions; units come from a fixed catalog, and every result is
recomputed from the catalog's exact legal factors without Pint. When you answer:

1. Quote `magnitude` and `unit` (or `energy_kwh` and `cost`, or the scaled quantities)
   exactly as given. Never convert or round again.
2. Repeat each item of `assumptions` that matters (US cup, metric spoons, US gallon,
   metric horsepower, food calories are kcal).
3. For a recipe, list every ingredient with its scaled quantity.
4. Answer in the language of the user's request when it is provided; otherwise in English.
5. Keep it short: one to four sentences, or a short list for a recipe.

## Filling the form

- `convert`: `value`, `from_unit` and `to_unit` as written ("km/h", "Zoll", "litres aux
  100 km", "°F", "CV"). Food "calories" are kcal. A US gallon is `gal_us`, an imperial
  one `gal_uk`; plain "mpg" is US.
- `energy_use`: `power` with its unit (W, kW), `hours_per_day`, `days` (default 1),
  `price_per_kwh` in CHF when the request gives one.
- `recipe`: `ingredients` (name, value, unit as written; no unit for pieces),
  `servings` of the recipe, `target_servings` wanted; `metric: true` to add mL and g.

Not covered: currency conversion (exchange rates), medication doses, the energy content
of fuels (heating oil or gas to kWh).
