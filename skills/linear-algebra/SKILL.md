---
name: linear-algebra
description: Linear algebra with exact fractions - determinant, inverse matrix, rank, reduced row echelon form (Gauss-Jordan), solving a linear system A x = b (unique, no or infinitely many solutions), matrix product and eigenvalues with the characteristic polynomial, with the row operations. Use for linear algebra exercises in high school or at university.
license: Apache-2.0
metadata:
  title: Linear Algebra
  version: "0.1.0"
  category: math
  level: workflow
  keywords: "matrice déterminant inverse matrice inverse rang échelonnée Gauss Jordan pivot système linéaire produit matriciel valeurs propres polynôme caractéristique vecteur algèbre linéaire, Matrix Determinante inverse Matrix Inverse Rang Stufenform Gauss Jordan Pivot lineares Gleichungssystem Matrixprodukt Eigenwerte charakteristisches Polynom Vektor lineare Algebra, matrice determinante inversa matrice inversa rango forma a scala Gauss Jordan pivot sistema lineare prodotto matriciale autovalori polinomio caratteristico vettore algebra lineare, matrix determinant inverse rank row echelon Gauss Jordan pivot linear system matrix product eigenvalues characteristic polynomial vector linear algebra"
---

# Linear Algebra

Python computes with exact fractions (Gauss-Jordan elimination); eigenvalues are the
roots of the characteristic polynomial, found by SymPy in a time-limited worker. A second
method checks every result (cofactor expansion, A·A⁻¹ = I, A·x = b, NumPy eigenvalues).
When you explain a result:

1. Quote `exact`, `matrix`, `solution`, `general_solution` and `eigenvalues` exactly as
   given (fractions stay fractions; add the decimal only from `decimal`).
2. Summarise the `steps` (row operations) in plain words.
3. For `solve`, say what `status` means: unique, none (inconsistent) or infinite (free
   variables can take any value).
4. Answer in the language of the user's request when it is provided; otherwise in English.

## Filling the form

Pick `operation`: `determinant`, `inverse`, `rank`, `rref`, `solve`, `multiply` or
`eigenvalues`. Copy matrix `a` one row per line, entries separated by spaces (`["2 1", "1 3"]`),
fractions as `1/3`. For `solve`, put the coefficients in `a` and the right-hand side in
`b` (`["5", "6"]`); for a system written as equations, one row per equation and one
column per unknown in the order x, y, z (write 0 for a missing unknown). For `multiply`,
put the second matrix in `b`. Up to 8 x 8.
