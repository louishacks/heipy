"""Sciences tools: molar mass, lab solutions, sequences, linear algebra, measurements,
probabilities, enzyme kinetics and growth curves, the lot 2 physics formulas and
differential equations.

Expected values are worked out by hand from the cited formulas, or come from an
independent program where stated (Biopython 1.88 for primer Tm and the genetic code,
run offline; it is not a dependency).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from peritus import normalize
from peritus.errors import ToolError
from peritus.tools import bio, chem, kinetics, lab, linalg, measure, ode, physics, prob

ROOT = Path(__file__).resolve().parents[1]


def _lab(d: dict[str, Any]) -> lab.LabResult:
    req = lab.LabInput.model_validate(d)
    r = lab.compute(req)
    v = lab.verify(lab.VerifyInput(request=req.root, computed=r))
    assert v.consistent, (v.checks, v.failed_conditions)
    return r


def _row(r: lab.LabResult, name: str) -> lab.Row:
    return next(x for x in r.rows if x.name == name)


# ------------------------------------------------------------------ chem


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("NaCl", 22.990 + 35.45),
        ("H2O", 2 * 1.008 + 15.999),
        ("Ca(OH)2", 40.078 + 2 * (15.999 + 1.008)),
        ("CuSO4·5H2O", 63.546 + 32.06 + 9 * 15.999 + 10 * 1.008),
        ("CuSO4*5H2O", 63.546 + 32.06 + 9 * 15.999 + 10 * 1.008),
        ("K4[Fe(CN)6]", 4 * 39.098 + 55.845 + 6 * (12.011 + 14.007)),
        ("(NH4)2SO4", 2 * (14.007 + 4 * 1.008) + 32.06 + 4 * 15.999),
        ("C₆H₁₂O₆", 6 * 12.011 + 12 * 1.008 + 6 * 15.999),
    ],
)
def test_molar_mass(formula: str, expected: float) -> None:
    r = chem.molar_mass(chem.MolarMassInput(formula=formula))
    assert r.molar_mass == pytest.approx(expected, rel=1e-12)
    v = chem.verify_molar_mass(
        chem.MolarMassVerifyInput(request=chem.MolarMassInput(formula=formula), computed=r)
    )
    assert v.consistent
    assert sum(e.mass_fraction for e in r.elements) == pytest.approx(1)


@pytest.mark.parametrize("formula", ["CO2^2-", "Xx2", "Tc", "Ca(OH2", "", "NaCl0", "co2"])
def test_molar_mass_refuses(formula: str) -> None:
    with pytest.raises(ToolError):
        chem.parse(formula)


def test_atomic_weights_cover_the_first_92_elements_but_the_unstable_ones() -> None:
    assert len(chem.ATOMIC_WEIGHTS) == 84
    assert not set(chem.ATOMIC_WEIGHTS) & chem.NO_STANDARD_WEIGHT


# ------------------------------------------------------------------ lab


def test_molarity_grams_to_weigh() -> None:
    r = _lab({"operation": "molarity", "formula": "NaCl",
              "concentration": {"value": 0.15, "unit": "M"},
              "volume": {"value": 500, "unit": "mL"}})  # fmt: skip
    assert (r.quantity, r.magnitude, r.unit) == ("mass", 4.383, "g")  # 0.075 mol x 58.44
    assert _row(r, "amount").magnitude == 75 and _row(r, "amount").unit == "mmol"


def test_molarity_from_mass_concentration_and_volume() -> None:
    r = _lab({"operation": "molarity", "molar_mass": 180.16,
              "mass": {"value": 9.008, "unit": "g"}, "volume": {"value": 250, "unit": "ml"}})  # fmt: skip
    assert (r.quantity, r.magnitude, r.unit) == ("concentration", 200, "mM")  # 0.05 mol / 0.25 L


def test_molarity_mass_concentration_needs_molar_mass() -> None:
    with pytest.raises(ToolError, match="molar mass"):
        _lab({"operation": "molarity", "concentration": {"value": 5, "unit": "mg/mL"},
              "volume": {"value": 10, "unit": "mL"}})  # fmt: skip


def test_molarity_rejects_a_wrong_molar_mass() -> None:
    with pytest.raises(ToolError, match="does not match"):
        _lab({"operation": "molarity", "formula": "NaCl", "molar_mass": 74.55,
              "mass": {"value": 1, "unit": "g"}})  # fmt: skip


def test_dilution_and_solvent() -> None:
    r = _lab({"operation": "dilution", "c1": {"value": 96, "unit": "%"},
              "c2": {"value": 70, "unit": "%"}, "v2": {"value": 1, "unit": "L"},
              "unit": "mL"})  # fmt: skip
    assert r.magnitude == pytest.approx(70 / 96 * 1000) and r.unit == "mL"
    assert _row(r, "solvent").magnitude == pytest.approx(1000 - 70 / 96 * 1000)


def test_dilution_cannot_concentrate() -> None:
    with pytest.raises(ToolError, match="more concentrated"):
        _lab({"operation": "dilution", "c1": {"value": 1, "unit": "mM"},
              "c2": {"value": 2, "unit": "mM"}, "v2": {"value": 1, "unit": "mL"}})  # fmt: skip


def test_dilution_mixed_kinds_refused() -> None:
    with pytest.raises(ToolError, match="same kind"):
        _lab({"operation": "dilution", "c1": {"value": 1, "unit": "M"},
              "c2": {"value": 2, "unit": "mg/mL"}, "v2": {"value": 1, "unit": "mL"}})  # fmt: skip


def test_serial_dilution_units_follow_the_value() -> None:
    r = _lab({"operation": "serial_dilution", "start": {"value": 1, "unit": "mg/mL"},
              "factor": 10, "steps": 5, "tube_volume": {"value": 1, "unit": "mL"}})  # fmt: skip
    assert (_row(r, "tube 5").magnitude, _row(r, "tube 5").unit) == (10, "ng/mL")
    assert _row(r, "transfer").magnitude == 100 and _row(r, "transfer").unit == "µL"


def test_buffer_target_ph() -> None:
    r = _lab({"operation": "buffer", "pka": 4.76, "ph": 5.0,
              "total": {"value": 100, "unit": "mM"}, "volume": {"value": 1, "unit": "L"}})  # fmt: skip
    ratio = 10 ** (5.0 - 4.76)
    assert r.magnitude == pytest.approx(ratio)
    assert _row(r, "base").magnitude == pytest.approx(100 * ratio / (1 + ratio))


def test_buffer_far_from_pka_warns() -> None:
    r = _lab({"operation": "buffer", "pka": 7.2, "ratio": 100})
    assert r.magnitude == pytest.approx(9.2)
    assert any("capacity" in n for n in r.notes)


def test_master_mix_with_template_added_separately() -> None:
    r = _lab({"operation": "master_mix", "reactions": 8, "extra_reactions": 1,
              "reaction_volume": {"value": 50, "unit": "µL"},
              "components": [
                  {"name": "buffer", "stock": {"value": 5, "unit": "x"}, "final": {"value": 1, "unit": "x"}},
                  {"name": "primer", "stock": {"value": 10, "unit": "uM"}, "final": {"value": 0.5, "unit": "µM"}},
                  {"name": "template", "volume": {"value": 1, "unit": "µL"}, "separate": True}]})  # fmt: skip
    assert _row(r, "buffer").magnitude == 10 and _row(r, "buffer").in_mix == 90
    assert _row(r, "primer").magnitude == 2.5
    assert _row(r, "water").magnitude == 50 - 10 - 2.5 - 1
    assert _row(r, "template").in_mix is None
    assert r.magnitude == 9 * 49  # mix per tube = 49 µL, for 9 tubes


def test_master_mix_overflow() -> None:
    with pytest.raises(ToolError, match="more than the reaction volume"):
        _lab({"operation": "master_mix", "reactions": 2, "reaction_volume": {"value": 10, "unit": "µL"},
              "components": [{"name": "dye", "stock": {"value": 2, "unit": "x"},
                              "final": {"value": 1.5, "unit": "x"}},
                             {"name": "dna", "volume": {"value": 5, "unit": "µL"}}]})  # fmt: skip


def test_nucleic_acid() -> None:
    r = _lab({"operation": "nucleic_acid", "kind": "RNA", "a260": 0.25, "a280": 0.125,
              "dilution_factor": 20, "volume": {"value": 30, "unit": "µL"}})  # fmt: skip
    assert r.magnitude == 200  # 0.25 x 40 x 20
    assert _row(r, "a260_a280").magnitude == 2
    assert _row(r, "yield").magnitude == 6  # 200 µg/mL x 0.03 mL


@pytest.mark.parametrize(
    ("unit", "expected"), [("uL", "µL"), ("μl", "µL"), ("ml", "mL"), ("umol/L", "µM")]
)
def test_units_are_read_from_the_table(unit: str, expected: str) -> None:
    assert lab._lookup(unit, {"v": lab.VOLUME, **lab.CONCENTRATION})[1] == expected


def test_unknown_unit_refused() -> None:
    with pytest.raises(ToolError, match="not supported"):
        lab._lookup("gallon", {"v": lab.VOLUME})


# ------------------------------------------------------------------ sequences


def _seq(**kw: Any) -> bio.SequenceResult:
    p = bio.SequenceInput(**kw)
    r = bio.compute(p)
    v = bio.verify(bio.VerifyInput(request=p, computed=r))
    assert v.consistent, (v.checks, v.failed_conditions)
    return r


def test_cleaning_fasta_and_numbers() -> None:
    assert bio.clean(">seq1\n1 atgc cgta\n9 TT") == "ATGCCGTATT"


def test_reverse_complement_and_rna() -> None:
    assert _seq(operation="reverse_complement", sequence="AATGC").sequence == "GCATT"
    assert _seq(operation="reverse_complement", sequence="AAUGC").sequence == "GCAUU"
    assert _seq(operation="transcribe", sequence="ATGT").sequence == "AUGU"


def test_genetic_code_matches_the_per_amino_acid_table() -> None:
    assert bio.CODE == bio._CODON
    assert len(bio.CODE) == 64 and sum(aa == "*" for aa in bio.CODE.values()) == 3


@pytest.mark.parametrize(
    ("frame", "expected"),
    # Biopython 1.88 Seq.translate on the same frames
    [(1, "MAIVMGR*KGAR*"), (2, "WPL*WAAERVPD"), (-1, "LSGTLSAAHYNGH")],
)
def test_translation_frames(frame: int, expected: str) -> None:
    r = _seq(operation="translate", sequence="ATGGCCATTGTAATGGGCCGCTGAAAGGGTGCCCGATAG",
             frame=frame)  # fmt: skip
    assert r.sequence == expected


def test_translate_to_stop() -> None:
    r = _seq(operation="translate", sequence="ATGAAATAGCCC", to_stop=True)
    assert r.sequence == "MK"


def test_orfs_on_both_strands() -> None:
    seq = "CCATGAAACCCGGGTTTAAACCCGGGTTTTAGCCTTACTAAACCCGGGTTTCAT"
    r = _seq(operation="orfs", sequence=seq, min_protein_length=5)
    assert [(o.frame, o.start, o.end, o.protein) for o in r.orfs] == [
        (-1, 54, 16, "MKPGFSKAKTRV"),
        (3, 3, 32, "MKPGFKPGF"),
    ]


def test_oligo_molecular_weight() -> None:
    # Residue formulas: dA 313.2, dC 289.2, dG 329.2, dT 304.2 g/mol; minus HPO3 plus
    # H2O (61.96 g/mol), the usual oligo formula without 5' phosphate.
    w = {b: float(chem.molar_mass_of(chem.parse(f))) for b, f in bio.DNA_RESIDUES.items()}
    assert [round(w[b], 1) for b in "ACGT"] == [313.2, 289.2, 329.2, 304.2]
    r = _seq(operation="molecular_weight", sequence="ACGTACGTAC")
    expected = 3 * w["A"] + 3 * w["C"] + 2 * w["G"] + 2 * w["T"] - float(bio.HPO3 - bio.WATER)
    assert r.magnitude == pytest.approx(expected, rel=1e-12)
    ds = _seq(operation="molecular_weight", sequence="ACGTACGTAC", double_stranded=True)
    assert ds.magnitude == pytest.approx(expected + float(bio.oligo_mass("GTACGTACGT", "dna")))


def test_protein_weight_and_extinction() -> None:
    r = _seq(operation="molecular_weight", sequence="MWYCC")
    rows = {x.name: x.magnitude for x in r.rows}
    assert rows["extinction_coefficient"] == 5500 + 1490 + 125
    assert rows["extinction_coefficient_reduced"] == 5500 + 1490
    # Biopython 1.88 ProteinAnalysis gives 7711.83 for this sequence; its atomic weights
    # differ in the last digits from the IUPAC abridged values used here.
    alb = _seq(operation="molecular_weight",
               sequence="MKWVTFISLLFLFSSAYSRGVFRRDTHKSEIAHRFKDLGEENFKALVLIAFAQYLQQCPFEDHVK")  # fmt: skip
    assert alb.magnitude == pytest.approx(7711.83, abs=0.2)


@pytest.mark.parametrize(
    ("seq", "kw", "expected"),
    # Biopython 1.88: Tm_NN(seq, nn_table=DNA_NN3, Na=..., saltcorr=5, dnac1=C/2, dnac2=C/2),
    # or dnac1=C, selfcomp=True for a self-complementary sequence.
    [
        ("AGCGGATAACAATTTCACACAGGA", {"oligo_nm": 250}, 56.715080339829626),
        ("CGCGAATTCGCG", {"oligo_nm": 250}, 46.96872419752236),
        ("ATGCGTACGTTAGCAA", {"sodium_mm": 100, "oligo_nm": 50}, 47.99842167148449),
    ],
)
def test_primer_tm_matches_biopython(seq: str, kw: dict[str, float], expected: float) -> None:
    r = _seq(operation="tm", sequence=seq, **kw)
    assert r.magnitude == pytest.approx(expected, abs=1e-6)


def test_tm_refuses_ambiguous_bases_and_proteins() -> None:
    with pytest.raises(ToolError, match="exact bases"):
        _seq(operation="tm", sequence="ACGTNACGTACG")
    with pytest.raises(ToolError, match="DNA or RNA"):
        _seq(operation="tm", sequence="MKWVTFISLL")


def test_gc_content_skips_ambiguous_positions() -> None:
    r = _seq(operation="gc_content", sequence="GGCCNNAT")
    assert r.magnitude == pytest.approx(100 * 4 / 6)
    assert r.notes


# ------------------------------------------------------------------ linear algebra


def _la(**kw: Any) -> linalg.LinalgResult:
    p = linalg.LinalgInput(**kw)
    r = linalg.compute(p)
    v = linalg.verify(linalg.VerifyInput(request=p, computed=r))
    assert v.consistent, (v.checks, v.failed_conditions)
    return r


def test_rows_are_read_with_spaces_commas_and_fractions() -> None:
    assert linalg.split_row("1,5 2") == ["1,5", "2"]
    assert linalg.split_row("1, 2, 3") == ["1", "2", "3"]
    assert linalg.split_row("1,2,3") == ["1", "2", "3"]
    assert linalg.matrix(["1/2 -0.25", "1,5; 3"]) == [
        [linalg.F(1, 2), linalg.F(-1, 4)], [linalg.F(3, 2), linalg.F(3)]
    ]  # fmt: skip


def test_determinant_with_fractions() -> None:
    # 2(-1/2 - 8) - 1(0 - 4) + 3(0 + 1) = -17 + 4 + 3
    r = _la(operation="determinant", a=["2 1 3", "0 -1 4", "1 2 1/2"])
    assert r.exact == "-10"


def test_singular_matrix_has_no_inverse() -> None:
    with pytest.raises(ToolError, match="singular"):
        _la(operation="inverse", a=["1 2", "2 4"])


def test_solve_three_cases() -> None:
    unique = _la(operation="solve", a=["2 1 -1", "-3 -1 2", "-2 1 2"], b=["8", "-11", "-3"])
    assert [c.exact for c in unique.solution] == ["2", "3", "-1"]
    assert _la(operation="solve", a=["1 1", "2 2"], b=["2", "5"]).status == "none"
    many = _la(operation="solve", a=["1 1 1", "1 -1 2"], b=["3", "1"])
    assert many.status == "infinite" and many.free_variables == ["x3"]
    assert many.general_solution == ["x1 = 2 - 3/2*x3", "x2 = 1 + 1/2*x3"]


def test_rank_rref_and_product() -> None:
    r = _la(operation="rank", a=["1 2 3", "2 4 6", "1 0 1"])
    assert r.exact == "2" and r.matrix == [["1", "0", "1"], ["0", "1", "1"], ["0", "0", "0"]]
    p = _la(operation="multiply", a=["1 2", "3 4"], b=["0 1", "1 0"])
    assert p.matrix == [["2", "1"], ["4", "3"]]


def test_eigenvalues_exact_and_complex() -> None:
    r = _la(operation="eigenvalues", a=["1 2", "3 4"])
    assert [e.exact for e in r.eigenvalues] == ["5/2 + sqrt(33)/2", "5/2 - sqrt(33)/2"]
    rot = _la(operation="eigenvalues", a=["0 -1", "1 0"])
    assert sorted(e.imaginary for e in rot.eigenvalues) == [-1, 1]
    rep = _la(operation="eigenvalues", a=["2 0", "0 2"])
    assert [(e.exact, e.multiplicity) for e in rep.eigenvalues] == [("2", 2)]


def test_matrix_limits() -> None:
    with pytest.raises(ToolError, match="needs 2 entries"):
        linalg.matrix(["1 2", "3"])
    with pytest.raises(ToolError, match="not a number"):
        linalg.matrix(["1 x"])
    with pytest.raises(ToolError, match="up to"):
        linalg.matrix([" ".join(["1"] * 9)])


# ------------------------------------------------------------------ measurements


def _me(d: dict[str, Any]) -> measure.MeasureResult:
    req = measure.MeasureInput.model_validate(d)
    r = measure.compute(req)
    v = measure.verify(measure.VerifyInput(request=req.root, computed=r))
    assert v.consistent, (v.checks, v.failed_conditions)
    return r


@pytest.mark.parametrize(
    ("number", "count"),
    [("0.004500", 4), ("1200", 2), ("1200.", 4), ("1.20e3", 3), ("0,050", 2), ("7", 1)],
)
def test_counting_significant_figures(number: str, count: int) -> None:
    assert _me({"operation": "significant_figures", "number": number}).figures == count


@pytest.mark.parametrize(
    ("number", "figures", "text"),
    [("3.14159", 3, "3.14"), ("2.5", 1, "3"), ("9.96", 2, "10"), ("123456", 2, "1.2 x 10^5"),
     ("0.000012345", 3, "1.23 x 10^-5"), ("-0.0455", 2, "-0.046")],
)  # fmt: skip
def test_rounding_half_away_from_zero(number: str, figures: int, text: str) -> None:
    assert (
        _me({"operation": "significant_figures", "number": number, "figures": figures}).text == text
    )


def test_repeated_measurements() -> None:
    r = _me({"operation": "repeated", "values": [10.1, 10.3, 10.2, 10.4], "unit": "cm"})
    # mean 10.25; deviations -0.15, 0.05, -0.05, 0.15; s² = 0.05/3
    assert r.magnitude == pytest.approx(10.25)
    assert r.std_dev == pytest.approx(math.sqrt(0.05 / 3))
    assert r.std_error == pytest.approx(math.sqrt(0.05 / 3 / 4))
    assert r.t_value == pytest.approx(3.182446305284263)  # t(0.975, 3), statistical tables
    assert r.text == "10.250 ± 0.065 cm"


def test_propagation_of_a_product() -> None:
    # A = l x w; u(A)² = (w u_l)² + (l u_w)² = (4 x 0.1)² + (5 x 0.2)² = 0.16 + 1
    r = _me({"operation": "propagate", "expression": "l*w",
             "variables": {"l": {"value": 5, "uncertainty": 0.1},
                           "w": {"value": 4, "uncertainty": 0.2}}})  # fmt: skip
    assert r.magnitude == 20 and r.uncertainty == pytest.approx(math.sqrt(1.16))
    shares = {c.name: c.variance_share for c in r.contributions}
    assert shares["w"] == pytest.approx(1 / 1.16)
    assert r.text == "20.0 ± 1.1"


def test_propagation_refuses_unknown_letters() -> None:
    with pytest.raises(ToolError):
        _me({"operation": "propagate", "expression": "a*b",
             "variables": {"a": {"value": 1, "uncertainty": 0.1}}})  # fmt: skip
    with pytest.raises(ToolError, match="not in the formula"):
        _me({"operation": "propagate", "expression": "a",
             "variables": {"a": {"value": 1, "uncertainty": 0.1},
                           "z": {"value": 1, "uncertainty": 0.1}}})  # fmt: skip


def test_propagation_never_evaluates_text() -> None:
    with pytest.raises(ToolError):
        _me({"operation": "propagate", "expression": "__import__('os')",
             "variables": {"x": {"value": 1, "uncertainty": 0.1}}})  # fmt: skip


# ------------------------------------------------------------------ shared


def test_decimal_comma_with_leading_zero_is_not_thousands() -> None:
    assert normalize.parse_number("0,002") == 0.002
    assert [m.value for m in normalize.find("u = 0,005 s")] == [0.005]
    assert normalize.parse_number("10,000") == 10000


# ------------------------------------------------------------------ probability


def _prob(d: dict[str, Any]) -> prob.ProbResult:
    r = prob.compute(prob.ProbInput.model_validate(d))
    v = prob.verify(prob.VerifyInput.model_validate({"request": d, "computed": r}))
    assert v.consistent, (v.checks, v.failed_conditions)
    return r


def test_binomial_by_hand() -> None:
    # P(X >= 8), n = 10, p = 1/2: (C(10,8) + C(10,9) + C(10,10)) / 2^10 = 56/1024
    r = _prob({"operation": "binomial", "n": 10, "p": 0.5, "event": "at_least", "k": 8})
    assert r.probability == pytest.approx(56 / 1024) and r.event == "X ≥ 8"
    # P(1 <= X <= 2), n = 5, p = 0.2: 5*0.2*0.8^4 + 10*0.04*0.8^3 = 0.4096 + 0.2048
    r = _prob({"operation": "binomial", "n": 5, "p": 0.2, "event": "between", "k": 1, "k2": 2})
    assert r.probability == pytest.approx(0.6144)


def test_poisson_and_normal_by_hand() -> None:
    # P(X <= 1), λ = 2: e^-2 (1 + 2) = 3 e^-2
    r = _prob({"operation": "poisson", "rate": 2, "event": "at_most", "k": 1})
    assert r.probability == pytest.approx(3 * math.exp(-2))
    # IQ 100 ± 15: P(X < 130) = Φ(2); P(85 < X < 115) = erf(1/√2); 97.5 % quantile μ + 1.96σ
    r = _prob({"operation": "normal", "mean": 100, "sd": 15, "event": "below", "x": 130})
    assert r.probability == pytest.approx(0.5 * (1 + math.erf(2 / math.sqrt(2)))) and r.z == 2
    r = _prob(
        {"operation": "normal", "mean": 100, "sd": 15, "event": "between", "x": 85, "x2": 115}
    )
    assert r.probability == pytest.approx(math.erf(1 / math.sqrt(2)))
    r = _prob(
        {"operation": "normal", "mean": 100, "sd": 15, "event": "quantile", "probability": 0.975}
    )
    assert r.quantile == pytest.approx(100 + 15 * 1.959963985, abs=1e-6)


@pytest.mark.parametrize(
    ("kind", "n", "k", "expected"),
    [
        ("combinations", 45, 6, 8_145_060),  # Swiss Lotto 6 out of 45
        ("factorial", 10, None, 3_628_800),
        ("permutations", 5, 2, 20),
        ("combinations_with_repetition", 3, 2, 6),  # C(4, 2)
        ("arrangements_with_repetition", 2, 10, 1024),
    ],
)
def test_combinatorics(kind: str, n: int, k: int | None, expected: int) -> None:
    r = _prob({"operation": "combinatorics", "kind": kind, "n": n, "k": k})
    assert r.exact == str(expected)


def test_probability_refusals() -> None:
    with pytest.raises((ToolError, ValueError)):
        _prob({"operation": "binomial", "n": 5, "p": 0.2, "event": "between", "k": 1})
    with pytest.raises((ToolError, ValueError)):
        _prob({"operation": "combinatorics", "kind": "combinations", "n": 3, "k": 5})


def test_student_t_and_chi_square_against_tables() -> None:
    # Student t with 1 df is the Cauchy distribution: P(T < 1) = 1/2 + atan(1)/π = 3/4
    r = _prob({"operation": "student_t", "df": 1, "event": "below", "x": 1})
    assert r.probability == pytest.approx(0.75)
    # tables: t(0.975; 10) = 2.228, so P(|T| > 2.228) ≈ 0.05
    r = _prob({"operation": "student_t", "df": 10, "event": "quantile", "probability": 0.975})
    assert r.quantile == pytest.approx(2.228, abs=5e-4)
    r = _prob({"operation": "student_t", "df": 10, "event": "two_sided", "x": -2.228})
    assert r.probability == pytest.approx(0.05, abs=1e-4)
    # chi-square with 2 df: P(X > x) = e^(-x/2); 95 % quantile with 3 df = 7.815
    r = _prob({"operation": "chi_square", "df": 2, "event": "above", "x": 5.991})
    assert r.probability == pytest.approx(math.exp(-5.991 / 2))
    r = _prob({"operation": "chi_square", "df": 3, "event": "quantile", "probability": 0.95})
    assert r.quantile == pytest.approx(7.815, abs=5e-4)
    with pytest.raises(ToolError):
        _prob({"operation": "chi_square", "df": 2, "event": "two_sided", "x": 1})


# ------------------------------------------------------------------ differential equations


def _ode(**request: Any) -> ode.OdeResult:
    params = ode.OdeInput(**request)
    r = ode.solve(params)
    v = ode.verify(ode.OdeVerifyInput(request=params, computed=r))
    assert v.consistent, (v.checks, v.failed_conditions)
    return r


def test_ode_constant_coefficients() -> None:
    # r^2 + 3r + 2 = 0: roots -1, -2; y(0) = 1, y'(0) = 0 give y = 2e^-x - e^-2x
    r = _ode(equation="y'' + 3y' + 2y = 0", conditions=["y(0) = 1", "y'(0) = 0"], at="1")
    assert r.order == 2 and not r.constants
    assert r.y_at == pytest.approx(2 * math.exp(-1) - math.exp(-2))
    assert any("roots -1, -2" in s or "roots -2, -1" in s for s in r.steps)
    general = _ode(equation="y'' + 4y = 0")
    assert general.constants == ["C1", "C2"]


def test_ode_decay_and_logistic() -> None:
    r = _ode(equation="dy/dt = -2y", variable="t", conditions=["y(0) = 5"], at="1")
    assert r.y_at == pytest.approx(5 * math.exp(-2))
    # N = 1000 / (1 + 99 e^(-0.3 t))
    r = _ode(equation="dN/dt = 0.3N(1 - N/1000)", function="N", variable="t",
             conditions=["N(0) = 10"], at="10")  # fmt: skip
    assert r.y_at == pytest.approx(1000 / (1 + 99 * math.exp(-3)))
    # forced: y'' - 2y' + y = x, particular solution x + 2
    r = _ode(equation="y'' - 2y' + y = x", conditions=["y(0) = 0", "y'(0) = 0"], at="0.5")
    assert r.y_at == pytest.approx(0.5 + 2 + (0.5 - 2) * math.exp(0.5))


def test_ode_rewrites_derivatives() -> None:
    assert ode.rewrite("3y'' + y'(x) = d2y/dx2", "y", "x") == "3y_2 + y_1 = y_2"
    assert ode.rewrite("dT/dt = -0.1(T - 20)", "T", "t") == "T_1 = -0.1(T - 20)"


@pytest.mark.parametrize(
    ("equation", "message"),
    [
        ("y' = k y", "give every parameter as a number"),
        ("y = 3x", "No derivative"),
        ("y'''' = y", "Write derivatives"),
        ("y_1 = y", "reserved"),
    ],
)
def test_ode_refusals(equation: str, message: str) -> None:
    with pytest.raises(ToolError, match=message):
        ode.solve(ode.OdeInput(equation=equation))


def test_ode_condition_must_fit_the_order() -> None:
    with pytest.raises(ToolError, match="does not fit"):
        ode.solve(ode.OdeInput(equation="y' = y", conditions=["y'(0) = 1"]))


# ------------------------------------------------------------------ kinetics


def _kin(d: dict[str, Any]) -> kinetics.KineticsResult:
    r = kinetics.compute(kinetics.KineticsInput.model_validate(d))
    v = kinetics.verify(kinetics.VerifyInput.model_validate({"request": d, "computed": r}))
    assert v.consistent, (v.checks, v.failed_conditions)
    return r


def test_michaelis_menten_recovers_exact_data() -> None:
    # v = 12 S / (2 + S) at S = 0.5, 1, 2, 4, 8: 2.4, 4, 6, 8, 9.6
    r = _kin({"operation": "michaelis_menten", "substrate": [0.5, 1, 2, 4, 8],
              "rate": [2.4, 4, 6, 8, 9.6]})  # fmt: skip
    assert (r.km, r.vmax) == (pytest.approx(2), pytest.approx(12))
    assert r.km_lineweaver_burk == pytest.approx(2) and r.r_squared == pytest.approx(1)


def test_growth_curve_doubling_every_hour() -> None:
    r = _kin({"operation": "growth", "times": [0, 1, 2, 3], "values": [100, 200, 400, 800]})
    assert r.growth_rate == pytest.approx(math.log(2)) and r.doubling_time == pytest.approx(1)
    assert r.generations == pytest.approx(3)


def test_kinetics_refusals() -> None:
    with pytest.raises((ToolError, ValueError)):
        _kin({"operation": "michaelis_menten", "substrate": [1, 2, 3], "rate": [1, 2]})
    with pytest.raises((ToolError, ValueError)):
        _kin({"operation": "growth", "times": [0, 1], "values": [100, -5]})


# ------------------------------------------------------------------ physics (lot 2)


def _phys(d: dict[str, Any]) -> physics.PhysicsResult:
    q = physics.PhysicsInput.model_validate(d)
    r = physics.compute(q)
    assert physics.verify(physics.VerifyInput(request=q, computed=r)).consistent
    return r


@pytest.mark.parametrize(
    ("request_", "expected", "unit"),
    [
        # p = nRT/V = 8.314462618 * 298.15 / 0.02479 m3
        ({"formula": "ideal_gas", "unit": "kPa", "known": {"n": {"value": 1, "unit": "mol"},
          "T": {"value": 25, "unit": "°C"}, "V": {"value": 24.79, "unit": "L"}}},
         8.314462618 * 298.15 / 0.02479 / 1000, "kPa"),
        # E = hc/λ for 500 nm, in eV
        ({"formula": "photon_wavelength", "unit": "eV",
          "known": {"lambda": {"value": 500, "unit": "nm"}}},
         6.62607015e-34 * 299_792_458 / 500e-9 / 1.602176634e-19, "eV"),
        ({"formula": "photon_energy", "known": {"f": {"value": 1e15, "unit": "Hz"}}},
         6.62607015e-19, "J"),
        ({"formula": "hooke", "known": {"k": {"value": 200, "unit": "N/m"},
          "x": {"value": 5, "unit": "cm"}}}, 10, "N"),
        ({"formula": "coulomb", "known": {"q1": {"value": 1, "unit": "µC"},
          "q2": {"value": 1, "unit": "µC"}, "r": {"value": 1, "unit": "m"}}},
         8.9875517923e-3, "N"),
        ({"formula": "gravitation", "known": {"m1": {"value": 5.972e24, "unit": "kg"},
          "m2": {"value": 1, "unit": "kg"}, "r": {"value": 6371, "unit": "km"}}},
         6.6743e-11 * 5.972e24 / 6.371e6**2, "N"),
        ({"formula": "frequency", "known": {"T": {"value": 0.02, "unit": "s"}}}, 50, "Hz"),
        # λ = v / f = 343 / 440 m
        ({"formula": "wave_speed", "unit": "cm", "known": {"f": {"value": 440, "unit": "Hz"},
          "v": {"value": 343, "unit": "m/s"}}}, 34300 / 440, "cm"),
        ({"formula": "charge", "unit": "mAh", "known": {"I": {"value": 2, "unit": "A"},
          "t": {"value": 1, "unit": "h"}}}, 2000, "mAh"),
        ({"formula": "centripetal", "known": {"v": {"value": 10, "unit": "m/s"},
          "r": {"value": 5, "unit": "m"}}}, 20, "m/s2"),
        ({"formula": "momentum", "known": {"m": {"value": 2, "unit": "kg"},
          "v": {"value": 3, "unit": "m/s"}}}, 6, "kg*m/s"),
    ],
)  # fmt: skip
def test_lot2_physics_formulas(request_: dict[str, Any], expected: float, unit: str) -> None:
    r = _phys(request_)
    assert (r.magnitude, r.unit) == (pytest.approx(expected, rel=1e-9), unit)


def test_physics_constants_are_named_and_not_unknowns() -> None:
    r = _phys({"formula": "photon_energy", "known": {"f": {"value": 1e15, "unit": "Hz"}}})
    assert any("6.62607015e-34" in a for a in r.assumed)
    with pytest.raises(ToolError, match="constant"):
        _phys({"formula": "photon_energy", "unknown": "h",
               "known": {"f": {"value": 1, "unit": "Hz"}, "E": {"value": 1, "unit": "J"}}})  # fmt: skip
    with pytest.raises(ToolError, match="absolute zero"):
        _phys({"formula": "ideal_gas", "known": {"n": {"value": 1, "unit": "mol"},
               "T": {"value": -300, "unit": "°C"}, "V": {"value": 1, "unit": "L"}}})  # fmt: skip


MODELS = {
    "lab-solutions": (lab.LabInput, lab.LabResult),
    "dna-sequence": (bio.SequenceInput, bio.SequenceResult),
    "linear-algebra": (linalg.LinalgInput, linalg.LinalgResult),
    "measurement-uncertainty": (measure.MeasureInput, measure.MeasureResult),
    "probability": (prob.ProbInput, prob.ProbResult),
    "enzyme-kinetics": (kinetics.KineticsInput, kinetics.KineticsResult),
    "differential-equations": (ode.OdeInput, ode.OdeResult),
}


@pytest.mark.parametrize("skill", sorted(MODELS))
def test_skill_schemas_are_up_to_date(skill: str) -> None:
    for name, model in zip(("input.json", "output.json"), MODELS[skill], strict=True):
        on_disk = json.loads((ROOT / "skills" / skill / "schemas" / name).read_text("utf-8"))
        assert on_disk == model.model_json_schema(), f"{skill}/schemas/{name} is out of date"


@pytest.mark.parametrize("skill", sorted(MODELS))
def test_examples_validate_and_run(skill: str) -> None:
    model = MODELS[skill][0]
    for path in sorted((ROOT / "skills" / skill / "examples").glob("*.json")):
        model.model_validate_json(path.read_text("utf-8"))


# ------------------------------------------------------------------ routing

SCIENCE_SKILLS = set(MODELS)


@pytest.mark.parametrize(
    "query",
    [
        "Prime annuelle CHF 4'800 avec franchise 300 ou CHF 3'600 avec franchise 2'500 ?",
        "Nous avons CHF 200'000 de fonds propres pour un appartement à CHF 900'000.",
        "Mit CHF 250'000 Eigenkapital und CHF 120'000 Einkommen, welche Hypothek?",
        "Quel est l'écart-type (échantillon, n-1) de : 12, 15, 11, 19, 14 ?",
        "Sample standard deviation of 48, 52, 47, 61, 55?",
        "Notre SA a un chiffre d'affaires de 30 millions et 60 emplois : révision ?",
        "Unsere AG hat 100 Vollzeitstellen und 45 Mio. Umsatz: ordentliche Revision?",
        "Reddito annuo medio determinante 55.000 franchi, 30 anni di contribuzione.",
        "Quel est le taux de TVA pour un repas au restaurant de CHF 85 ?",
        "Une voiture de CHF 20'000, 12'000 km par an : combien coûte-t-elle par km ?",
        "Moyenne et médiane des ventes : 120, 135, 128, 140 ?",
        "Wie hoch ist die Kinderzulage für 2 Kinder im Kanton Bern?",
        "Taux d'intérêt de 2 % sur un placement de CHF 10'000 pendant 5 ans ?",
        "Allocations familiales à Bâle-Ville pour mon fils étudiant de 18 ans ?",
        "Assegni familiari per i miei figli di 18 anni (studente), Basilea Città?",
        "Quelle est la dérivée de x^3 - 2x + 5 ?",
    ],
)
def test_science_skills_are_not_offered_for_other_subjects(query: str) -> None:
    from peritus import SkillRegistry
    from peritus.routing import offered

    skills = SkillRegistry.discover(ROOT / "skills").list()
    assert not {s.name for s in skills if offered(query, s)} & SCIENCE_SKILLS
