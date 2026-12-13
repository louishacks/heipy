---
name: enzyme-kinetics
description: Enzyme kinetics and growth curves from lab data - Michaelis-Menten Km and Vmax by non-linear least squares (with standard errors, R² and the Lineweaver-Burk estimate for comparison), and exponential growth of cells or bacteria (specific growth rate, doubling time, number of generations) from OD or cell counts. Use for biochemistry and microbiology practicals and research data.
license: Apache-2.0
metadata:
  title: Enzyme Kinetics and Growth Curves
  version: "0.1.0"
  category: biology
  level: workflow
  keywords: "cinétique enzymatique enzyme Michaelis-Menten Km Vmax vitesse initiale substrat Lineweaver-Burk affinité courbe de croissance bactéries levures cellules culture DO600 densité optique taux de croissance spécifique temps de doublement temps de génération, Enzymkinetik Enzym Michaelis-Menten Km Vmax Anfangsgeschwindigkeit Substrat Lineweaver-Burk Affinität Wachstumskurve Bakterien Hefe Zellen Kultur OD600 optische Dichte Wachstumsrate Verdopplungszeit Generationszeit, cinetica enzimatica enzima Michaelis-Menten Km Vmax velocità iniziale substrato Lineweaver-Burk affinità curva di crescita batteri lieviti cellule coltura OD600 densità ottica tasso di crescita specifico tempo di raddoppio tempo di generazione, enzyme kinetics Michaelis-Menten Km Vmax initial rate substrate Lineweaver-Burk affinity growth curve bacteria yeast cells culture OD600 optical density specific growth rate doubling time generation time"
---

# Enzyme Kinetics and Growth Curves

SciPy fits the Michaelis-Menten curve by non-linear least squares; growth is a
least-squares line through ln(N). A second computation checks every result (a refit
from another starting point and a check that no nearby value fits better; the growth
regression again in exact fractions). When you explain a result:

1. Quote `km`, `vmax` (with `km_se`, `vmax_se`), `growth_rate`, `doubling_time`,
   `generations` and `r_squared` exactly as given, with the units of the request.
2. For Michaelis-Menten, say the Lineweaver-Burk values are for comparison only.
3. Repeat every item of `notes` (saturation, exponential phase).
4. Answer in the language of the user's request when it is provided; otherwise in English.

## Filling the form

- `michaelis_menten`: `substrate` concentrations and initial `rate` values in the same
  order (at least 3 different concentrations), with `substrate_unit` and `rate_unit`.
- `growth`: `times` and `values` (OD, cells/mL or biomass) in the same order, and
  `time_unit` (`h`, `min`). For only a start and an end value, give two points.
