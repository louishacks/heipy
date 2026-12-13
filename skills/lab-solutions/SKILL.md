---
name: lab-solutions
description: Laboratory solution calculations for biology, biotech and chemistry - molar mass of a chemical formula, molarity (grams to weigh, volume, concentration), dilution C1V1 = C2V2, serial dilutions, buffer pH with Henderson-Hasselbalch, PCR master mix for n reactions, and DNA or RNA concentration from A260. Use when preparing solutions at the bench, in a practical class or a research lab.
license: Apache-2.0
metadata:
  title: Lab Solutions
  version: "0.1.0"
  category: biology
  level: workflow
  keywords: "masse molaire molarité molaire concentration solution diluer dilution solution mère stock dilution en série tampon pKa Henderson-Hasselbalch mix PCR master mix réactions amorces dNTP polymérase absorbance A260 ADN ARN ng/µL peser laboratoire, Molmasse molare Masse Molarität Konzentration Lösung verdünnen Verdünnung Stammlösung Verdünnungsreihe Puffer pKa Henderson-Hasselbalch Mastermix PCR Reaktionen Primer dNTP Polymerase Absorption A260 DNA RNA einwiegen Labor, massa molare molarità concentrazione soluzione diluire diluizione soluzione madre diluizioni seriali tampone pKa Henderson-Hasselbalch master mix PCR reazioni primer dNTP polimerasi assorbanza A260 DNA RNA pesare laboratorio, molar mass molarity concentration solution dilute dilution stock serial dilution buffer pKa Henderson-Hasselbalch master mix PCR reactions primers dNTP polymerase absorbance A260 DNA RNA weigh lab"
---

# Lab Solutions

Python reads the formula and the units from fixed tables (IUPAC atomic weights, exact unit
factors), computes with exact fractions and puts every result back into its equation.
When you explain a result:

1. Quote `magnitude` and `unit`, and the values of `rows`, exactly as given. Never
   convert units or recompute.
2. Show the `equation`, then the `steps`.
3. Repeat every item of `notes` (assumptions, buffer capacity, linear range).
4. Answer in the language of the user's request when it is provided; otherwise in English.

## Filling the form

Pick `operation` and copy each value with its unit as written (`mL`, `µL`, `mM`, `mg/mL`,
`x`, `%`, `U/µL`):

| operation | what to give |
|---|---|
| molar_mass | `formula`, e.g. NaCl, Ca(OH)2, CuSO4·5H2O (element symbols are case-sensitive) |
| molarity | `formula` (or `molar_mass` in g/mol) and two of `mass`, `volume`, `concentration`; or only `mass` or `amount` to convert grams and moles |
| dilution | three of `c1` (stock), `v1` (stock volume), `c2` (final), `v2` (final volume) |
| serial_dilution | `start` concentration, `factor` (10 for 1:10), `steps`, optional `tube_volume` |
| buffer | `pka` (always from the request) and one of: target `ph`, `ratio` [A-]/[HA], or `base` and `acid`; optional `total` concentration and `volume` |
| master_mix | `reactions`, `reaction_volume`, `components` (each with `stock` and `final`, or a fixed `volume`; `separate` for template DNA), `excess_percent` or `extra_reactions` |
| nucleic_acid | `kind` (dsDNA, ssDNA, RNA), `a260`, optional `a280`, `a230`, `dilution_factor`, `volume` |

Never supply a pKa, a molar mass or a concentration the request does not give. If the
request names a compound without its formula, write its formula in `formula` only when
it is unambiguous (NaCl, glucose C6H12O6); the confirmation card shows it to the user.
