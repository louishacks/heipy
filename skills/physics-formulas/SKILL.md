---
name: physics-formulas
description: School physics formulas solved for any unknown, with unit conversion - free fall (distance, speed), constant speed, acceleration, force, weight, Ohm's law, electric power, kinetic and potential energy, work, power, pressure, density, heat, ideal gas, waves, photons, momentum, gravitation, Coulomb's law, centripetal acceleration and springs. Use for physics exercises at school or in an apprenticeship.
license: Apache-2.0
metadata:
  title: Physics Formulas
  version: "0.1.0"
  category: physics
  level: workflow
  keywords: "physique chute libre vitesse accélération force poids loi d'Ohm tension résistance courant puissance énergie cinétique potentielle travail pression masse volumique chaleur gaz parfait onde longueur d'onde fréquence photon impulsion gravitation Coulomb centripète ressort Hooke, Physik freier Fall Geschwindigkeit Beschleunigung Kraft Gewichtskraft ohmsches Gesetz Spannung Widerstand Strom Leistung Energie kinetische potentielle Arbeit Druck Dichte Wärme ideales Gas Welle Wellenlänge Frequenz Periodendauer Photon Impuls Gravitation Coulomb Zentripetal Feder Hooke, fisica caduta libera velocità accelerazione forza peso legge di Ohm tensione resistenza corrente potenza energia cinetica potenziale lavoro pressione densità calore gas perfetto onda lunghezza d'onda frequenza fotone impulso gravitazione Coulomb centripeta molla Hooke, physics free fall speed acceleration force weight Ohm voltage resistance current power energy kinetic potential work pressure density heat ideal gas wave wavelength frequency photon momentum gravitation Coulomb centripetal spring Hooke"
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
| ideal_gas | p = n*R*T/V (T absolute: K, or °C converted) |
| wave_speed | v = f*lambda |
| frequency | f = 1/T (T: period) |
| photon_energy | E = h*f |
| photon_wavelength | E = h*c/lambda |
| momentum | p = m*v |
| gravitation | F = G*m1*m2/r^2 |
| coulomb | F = k*q1*q2/r^2 (charges as magnitudes) |
| centripetal | a = v^2/r |
| charge | Q = I*t |
| hooke | F = k*x (k: spring constant) |

g is 9.81 m/s² unless the request gives another value. The constants R, h, c, G and the
Coulomb constant k are filled in by Peritus (exact SI 2019 values, CODATA 2018 for G and
k): never put them in `known`.
