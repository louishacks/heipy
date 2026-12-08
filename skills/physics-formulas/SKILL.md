---
name: physics-formulas
description: School physics formulas solved for any unknown, with unit conversion - free fall (distance, speed), constant speed, acceleration, force, weight, Ohm's law, electric power, kinetic and potential energy, work, power, pressure, density and heat. Use for physics exercises at school or in an apprenticeship.
license: Apache-2.0
metadata:
  title: Physics Formulas
  version: "0.1.0"
  category: physics
  level: workflow
  keywords: "physique chute libre vitesse accélération force poids loi d'Ohm tension résistance courant puissance énergie cinétique potentielle travail pression masse volumique chaleur, Physik freier Fall Geschwindigkeit Beschleunigung Kraft Gewichtskraft ohmsches Gesetz Spannung Widerstand Strom Leistung Energie kinetische potentielle Arbeit Druck Dichte Wärme, fisica caduta libera velocità accelerazione forza peso legge di Ohm tensione resistenza corrente potenza energia cinetica potenziale lavoro pressione densità calore, physics free fall speed acceleration force weight Ohm voltage resistance current power energy kinetic potential work pressure density heat"
---

# Physics Formulas

The formula comes from a fixed table, units are converted to SI with exact factors,
SymPy rearranges the formula for the unknown, and the result is put back into the
original formula with exact fractions. When you explain a result:

1. Quote `magnitude` and `unit` exactly as given. Never recompute or convert again.
2. Show `equation`, then `solved`, then the values used (`steps`).
3. If `assumed` is not empty, say which constant was assumed (for example g = 9.81 m/s²).
4. Answer in the language of the user's request when it is provided; otherwise in English.

## Filling the form

Pick the `formula`. Put each value the request gives in `known` under the formula's
letter, with its unit as written (`km/h`, `kJ`, `mA`, `°C`...). Leave out the unknown;
set `unit` when the request asks for the answer in a given unit. Letters:

| formula | equation |
|---|---|
| free_fall_distance | h = g*t^2/2 |
| free_fall_speed | v = g*t |
| speed | v = d/t |
| acceleration | a = v/t |
| newton | F = m*a |
| weight | F = m*g |
| ohm | U = R*I |
| electric_power | P = U*I |
| kinetic_energy | E = m*v^2/2 |
| potential_energy | E = m*g*h |
| work | W = F*d |
| power | P = E/t |
| pressure | p = F/A |
| density | rho = m/V |
| heat | Q = m*c*T (T: temperature difference) |

g is 9.81 m/s² unless the request gives another value.
