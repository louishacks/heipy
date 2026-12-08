"""DNA, RNA and protein sequences: GC content, reverse complement, transcription,
translation, open reading frames, molecular weight, extinction coefficient and primer Tm.

Sources (facts and published parameters, cited in every result):
- Genetic code: NCBI translation table 1 (the standard code).
- Molecular weights: residue formulas summed with IUPAC standard atomic weights
  (`peritus.tools.chem`); oligonucleotides without 5' phosphate (5'-OH, 3'-OH).
- Protein extinction coefficient at 280 nm: Pace et al., Protein Sci. 4 (1995) 2411.
- Tm: Wallace rule (Wallace et al. 1979), GC formula Tm = 64.9 + 41 (GC - 16.4) / N
  (Marmur and Doty 1962, as used for primers), nearest-neighbour model with the unified
  parameters of SantaLucia, PNAS 95 (1998) 1460 and its sodium correction.

`bio.verify` recomputes each result with a different method: counts with `str.count`,
translation with a codon table written per amino acid, molecular weight from the
molecule's total formula, nearest-neighbour sums on the complementary strand.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from peritus.errors import ToolError
from peritus.tools import chem
from peritus.tools.registry import ToolRegistry
from peritus.verify import Check, Tolerance, Verification, check, exact, verification

MAX_LENGTH = 20_000
DNA = set("ACGT")
RNA = set("ACGU")
AMBIGUOUS = set("NRYSWKMBDHV")
PROTEIN = set("ACDEFGHIKLMNPQRSTVWY")
_COMPLEMENT = str.maketrans("ACGTUNRYSWKMBDHV", "TGCAANYRSWMKVHDB")

# NCBI translation table 1, codons in TCAG order (first base slowest).
_BASES = "TCAG"
_AAS = "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG"
CODE = {
    a + b + c: _AAS[16 * i + 4 * j + k]
    for i, a in enumerate(_BASES)
    for j, b in enumerate(_BASES)
    for k, c in enumerate(_BASES)
}

# Residue formulas: nucleoside monophosphates and amino acids minus one water.
DNA_RESIDUES = {"A": "C10H12N5O5P", "C": "C9H12N3O6P", "G": "C10H12N5O6P", "T": "C10H13N2O7P"}
RNA_RESIDUES = {"A": "C10H12N5O6P", "C": "C9H12N3O7P", "G": "C10H12N5O7P", "U": "C9H11N2O8P"}
AA_RESIDUES = {
    "G": "C2H3NO", "A": "C3H5NO", "S": "C3H5NO2", "P": "C5H7NO", "V": "C5H9NO",
    "T": "C4H7NO2", "C": "C3H5NOS", "L": "C6H11NO", "I": "C6H11NO", "N": "C4H6N2O2",
    "D": "C4H5NO3", "Q": "C5H8N2O2", "K": "C6H12N2O", "E": "C5H7NO3", "M": "C5H9NOS",
    "H": "C6H7N3O", "F": "C9H9NO", "R": "C6H12N4O", "Y": "C9H9NO2", "W": "C11H10N2O",
}  # fmt: skip
# Pace et al. 1995, M^-1 cm^-1 at 280 nm.
EXT_W, EXT_Y, EXT_CYSTINE = 5500, 1490, 125

# SantaLucia 1998 unified nearest-neighbour parameters, 1 M NaCl:
# (dH kcal/mol, dS cal/(K mol)); key = 5'->3' top-strand dinucleotide.
_NN_UNIQUE = {
    "AA": (-7.9, -22.2), "AT": (-7.2, -20.4), "TA": (-7.2, -21.3), "CA": (-8.5, -22.7),
    "GT": (-8.4, -22.4), "CT": (-7.8, -21.0), "GA": (-8.2, -22.2), "CG": (-10.6, -27.2),
    "GC": (-9.8, -24.4), "GG": (-8.0, -19.9),
}  # fmt: skip
INIT_GC = (0.1, -2.8)  # per terminal G·C pair
INIT_AT = (2.3, 4.1)  # per terminal A·T pair
SYMMETRY = (0.0, -1.4)
R_CAL = 1.987  # gas constant, cal/(K mol), as in SantaLucia 1998


def reverse_complement(seq: str) -> str:
    rna = "U" in seq
    out = seq.translate(_COMPLEMENT)[::-1]
    return out.replace("T", "U") if rna else out


def _nn(pair: str) -> tuple[float, float]:
    if pair in _NN_UNIQUE:
        return _NN_UNIQUE[pair]
    return _NN_UNIQUE[reverse_complement(pair)]


Kind = Literal["dna", "rna", "protein"]
Operation = Literal[
    "gc_content", "reverse_complement", "transcribe", "translate", "orfs",
    "molecular_weight", "tm",
]  # fmt: skip


class SequenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Operation
    sequence: str = Field(
        max_length=MAX_LENGTH * 2,
        description="The sequence as given (FASTA header, spaces and numbers are ignored).",
    )
    kind: Kind | None = Field(default=None, description="dna, rna or protein; default: guessed.")
    frame: int = Field(default=1, ge=-3, le=3, description="Reading frame 1-3, or -1 to -3 "
                       "on the reverse complement.")  # fmt: skip
    to_stop: bool = Field(default=False, description="Translate only up to the first stop.")
    double_stranded: bool = Field(default=False, description="Molecular weight of the duplex.")
    min_protein_length: int = Field(default=30, ge=5, le=2000, description="Shortest ORF, in "
                                    "amino acids.")  # fmt: skip
    sodium_mm: float = Field(default=50, gt=0, le=2000, description="Na+ in mM (Tm).")
    oligo_nm: float = Field(default=250, gt=0, le=10**6, description="Primer concentration in "
                            "nM (Tm).")  # fmt: skip


class Row(BaseModel):
    name: str
    magnitude: float
    unit: str


class Orf(BaseModel):
    frame: int
    start: int = Field(description="1-based position of A of ATG on the given strand.")
    end: int = Field(description="1-based position of the last base of the stop codon.")
    length_aa: int
    protein: str


class SequenceResult(BaseModel):
    operation: str
    kind: str
    length: int
    sequence: str | None = Field(default=None, description="The resulting sequence.")
    magnitude: float | None = Field(default=None, description="Headline number.")
    unit: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    rows: list[Row] = Field(default_factory=list)
    orfs: list[Orf] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    source: str = ""


def clean(text: str) -> str:
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith(">")]
    seq = re.sub(r"[\s\d\-.*/]", "", "".join(lines)).upper()
    if not seq:
        raise ToolError("Give a sequence")
    if len(seq) > MAX_LENGTH:
        raise ToolError(f"Sequence longer than {MAX_LENGTH} letters")
    bad = sorted(set(seq) - PROTEIN - AMBIGUOUS - set("UXBZ"))
    if bad:
        raise ToolError(f"Not sequence letters: {', '.join(bad)}")
    return seq


def guess_kind(seq: str, given: Kind | None) -> Kind:
    letters = set(seq)
    nucleic = letters <= DNA | RNA | AMBIGUOUS
    if given is None:
        if nucleic and not ({"T", "U"} <= letters) and len(letters - AMBIGUOUS - {"N"}) >= 2:
            return "rna" if "U" in letters else "dna"
        if letters <= PROTEIN | set("X"):
            return "protein"
        raise ToolError("Say whether the sequence is DNA, RNA or protein")
    if given == "dna" and not letters <= DNA | AMBIGUOUS:
        raise ToolError("A DNA sequence has only A, C, G, T (and IUPAC codes such as N)")
    if given == "rna" and not letters <= RNA | AMBIGUOUS:
        raise ToolError("An RNA sequence has only A, C, G, U (and IUPAC codes such as N)")
    if given == "protein" and not letters <= PROTEIN | set("X"):
        raise ToolError("A protein sequence has the 20 one-letter amino acid codes (and X)")
    return given


def _need_nucleic(kind: Kind, operation: str) -> None:
    if kind == "protein":
        raise ToolError(f"{operation} needs a DNA or RNA sequence")


def _unambiguous(seq: str, operation: str) -> None:
    amb = sorted(set(seq) & AMBIGUOUS)
    if amb:
        raise ToolError(f"{operation} needs exact bases; the sequence has {', '.join(amb)}")


def translate(seq: str, frame: int, to_stop: bool) -> str:
    dna = seq.replace("U", "T")
    if frame < 0:
        dna = reverse_complement(dna)
    dna = dna[abs(frame) - 1 :]
    out = []
    for i in range(0, len(dna) - 2, 3):
        aa = CODE.get(dna[i : i + 3], "X")
        if aa == "*" and to_stop:
            break
        out.append(aa)
    return "".join(out)


def find_orfs(seq: str, min_aa: int) -> list[Orf]:
    dna = seq.replace("U", "T")
    n = len(dna)
    found: list[Orf] = []
    for strand in (1, -1):
        s = dna if strand == 1 else reverse_complement(dna)
        for offset in range(3):
            i = offset
            while i + 3 <= n:
                if s[i : i + 3] == "ATG":
                    j = i
                    protein = []
                    while j + 3 <= n and CODE.get(s[j : j + 3], "X") != "*":
                        protein.append(CODE.get(s[j : j + 3], "X"))
                        j += 3
                    if j + 3 <= n and len(protein) >= min_aa:  # ends with a stop codon
                        start, end = i + 1, j + 3
                        if strand == -1:  # positions on the given strand
                            start, end = n - i, n - j - 2
                        found.append(Orf(frame=strand * (offset + 1), start=start, end=end,
                                         length_aa=len(protein), protein="".join(protein)))  # fmt: skip
                    i = j + 3  # nested ATGs belong to the same ORF
                else:
                    i += 3
    found.sort(key=lambda o: (-o.length_aa, o.frame, o.start))
    return found[:20]


def _formula_mass(counts: Counter[str], residues: dict[str, str]) -> Fraction:
    return sum(
        (chem.molar_mass_of(chem.parse(residues[b])) * n for b, n in counts.items()),
        Fraction(0),
    )


WATER = chem.molar_mass_of({"H": 2, "O": 1})
HPO3 = chem.molar_mass_of({"H": 1, "P": 1, "O": 3})


def oligo_mass(seq: str, kind: Kind) -> Fraction:
    residues = RNA_RESIDUES if kind == "rna" else DNA_RESIDUES
    return _formula_mass(Counter(seq), residues) - HPO3 + WATER


def protein_mass(seq: str) -> Fraction:
    return _formula_mass(Counter(seq), AA_RESIDUES) + WATER


def nearest_neighbour(seq: str) -> tuple[float, float, bool]:
    """(dH kcal/mol, dS cal/(K mol) at 1 M Na+, self-complementary)."""
    dh = ds = 0.0
    for i in range(len(seq) - 1):
        h, s = _nn(seq[i : i + 2])
        dh += h
        ds += s
    for end in (seq[0], seq[-1]):
        h, s = INIT_GC if end in "GC" else INIT_AT
        dh += h
        ds += s
    sym = seq == reverse_complement(seq)
    if sym:
        dh += SYMMETRY[0]
        ds += SYMMETRY[1]
    return dh, ds, sym


def tm_nn(seq: str, sodium_mm: float, oligo_nm: float) -> tuple[float, float, float]:
    dh, ds, sym = nearest_neighbour(seq)
    ds_salt = ds + 0.368 * (len(seq) - 1) * math.log(sodium_mm / 1000)
    ct = oligo_nm * 1e-9
    x = 1 if sym else 4
    tm = dh * 1000 / (ds_salt + R_CAL * math.log(ct / x)) - 273.15
    return tm, dh, ds_salt


def _counts(seq: str) -> dict[str, int]:
    return dict(sorted(Counter(seq).items()))


def _gc(p: SequenceInput, seq: str, kind: Kind) -> SequenceResult:
    _need_nucleic(kind, "GC content")
    c = Counter(seq)
    gc = c["G"] + c["C"] + c["S"]
    known = sum(n for b, n in c.items() if b in "ACGTUSW")
    if known == 0:
        raise ToolError("No A, C, G, T or U in the sequence")
    pct = 100 * gc / known
    notes = []
    if known < len(seq):
        notes.append(f"{len(seq) - known} ambiguous positions (N...) are left out of the count.")
    return SequenceResult(
        operation=p.operation, kind=kind, length=len(seq), magnitude=pct, unit="%",
        counts=_counts(seq), rows=[Row(name="gc_count", magnitude=gc, unit="bases"),
                                   Row(name="at_count", magnitude=known - gc, unit="bases")],
        steps=[f"GC = (G + C) / (A + C + G + T) = {gc} / {known} = {pct:.4f} %"], notes=notes,
    )  # fmt: skip


def compute(p: SequenceInput) -> SequenceResult:
    seq = clean(p.sequence)
    kind = guess_kind(seq, p.kind)
    op = p.operation
    if op == "gc_content":
        return _gc(p, seq, kind)
    if op == "reverse_complement":
        _need_nucleic(kind, "Reverse complement")
        out = reverse_complement(seq)
        return SequenceResult(operation=op, kind=kind, length=len(seq), sequence=out,
                              steps=["Complement each base (A-T, C-G), then read 5' to 3'"])  # fmt: skip
    if op == "transcribe":
        if kind != "dna":
            raise ToolError("Transcription needs a DNA sequence (the coding strand)")
        return SequenceResult(operation=op, kind=kind, length=len(seq),
                              sequence=seq.replace("T", "U"),
                              steps=["mRNA = coding strand with U instead of T"],
                              notes=["The given strand is read as the coding (sense) strand."])  # fmt: skip
    if op == "translate":
        _need_nucleic(kind, "Translation")
        if p.frame == 0:
            raise ToolError("Frame is 1, 2, 3, -1, -2 or -3")
        protein = translate(seq, p.frame, p.to_stop)
        notes = []
        usable = len(seq) - (abs(p.frame) - 1)
        if usable % 3:
            notes.append(f"{usable % 3} base(s) at the end do not make a full codon.")
        if not protein.startswith("M"):
            notes.append("The frame does not start with ATG (methionine).")
        return SequenceResult(
            operation=op, kind=kind, length=len(seq), sequence=protein,
            magnitude=float(len(protein)), unit="amino acids",
            counts={"stops": protein.count("*")},
            steps=[f"Frame {p.frame}: codons read 5' to 3' with the standard genetic code"],
            notes=notes, source="NCBI translation table 1 (standard code)",
        )  # fmt: skip
    if op == "orfs":
        _need_nucleic(kind, "ORF search")
        orfs = find_orfs(seq, p.min_protein_length)
        return SequenceResult(
            operation=op, kind=kind, length=len(seq), orfs=orfs,
            magnitude=float(orfs[0].length_aa) if orfs else 0.0, unit="amino acids",
            steps=["ATG to the first stop codon in the 6 frames, longest first",
                   f"{len(orfs)} ORF(s) of at least {p.min_protein_length} amino acids"],
            source="NCBI translation table 1 (standard code); start codon ATG only",
        )  # fmt: skip
    if op == "molecular_weight":
        return _mw(p, seq, kind)
    return _tm(p, seq, kind)


def _mw(p: SequenceInput, seq: str, kind: Kind) -> SequenceResult:
    if kind == "protein":
        if "X" in seq:
            raise ToolError("Molecular weight needs every amino acid (no X)")
        mw = protein_mass(seq)
        c = Counter(seq)
        rows = [Row(name="molecular_weight_kda", magnitude=float(mw) / 1000, unit="kDa")]
        reduced = EXT_W * c["W"] + EXT_Y * c["Y"]
        cystines = reduced + EXT_CYSTINE * (c["C"] // 2)
        rows += [
            Row(name="extinction_coefficient", magnitude=cystines, unit="M^-1 cm^-1"),
            Row(name="extinction_coefficient_reduced", magnitude=reduced, unit="M^-1 cm^-1"),
        ]
        notes = []
        if reduced:
            rows.append(Row(name="a280_1mg_ml", magnitude=cystines / float(mw), unit="AU"))
        else:
            notes.append("No Trp or Tyr: the protein cannot be measured at 280 nm.")
        return SequenceResult(
            operation=p.operation, kind=kind, length=len(seq), magnitude=float(mw), unit="g/mol",
            counts=_counts(seq), rows=rows, notes=notes,
            steps=["MW = sum of residue masses + one water (H2O)",
                   f"epsilon280 = {c['W']} W x 5500 + {c['Y']} Y x 1490 + {c['C'] // 2} "
                   f"cystines x 125 = {cystines} M^-1 cm^-1"],
            source=f"{chem.SOURCE}; extinction coefficient: Pace et al. 1995",
        )  # fmt: skip
    _unambiguous(seq, "Molecular weight")
    if kind == "dna" and "U" in seq or kind == "rna" and "T" in seq:
        raise ToolError("Mixed T and U")
    mw = oligo_mass(seq, kind)
    rows = []
    steps = ["MW = sum of nucleotide residues - HPO3 + H2O (5'-OH, 3'-OH)"]
    head = mw
    if p.double_stranded:
        other = oligo_mass(reverse_complement(seq), kind)
        head = mw + other
        rows.append(Row(name="single_strand", magnitude=float(mw), unit="g/mol"))
        rows.append(Row(name="complementary_strand", magnitude=float(other), unit="g/mol"))
        steps.append("Duplex = both strands")
    return SequenceResult(
        operation=p.operation, kind=kind, length=len(seq), magnitude=float(head), unit="g/mol",
        counts=_counts(seq), rows=rows, steps=steps,
        notes=["Oligonucleotide without 5' phosphate; add 79.98 g/mol per 5' phosphate."],
        source=chem.SOURCE,
    )  # fmt: skip


def _tm(p: SequenceInput, seq: str, kind: Kind) -> SequenceResult:
    _need_nucleic(kind, "Tm")
    _unambiguous(seq, "Tm")
    if kind == "rna":
        raise ToolError("The Tm parameters here are for DNA primers")
    if len(seq) < 6 or len(seq) > 60:
        raise ToolError("Tm is computed for primers of 6 to 60 bases")
    c = Counter(seq)
    at, gc = c["A"] + c["T"], c["G"] + c["C"]
    wallace = 2 * at + 4 * gc
    basic = 64.9 + 41 * (gc - 16.4) / len(seq)
    tm, dh, ds = tm_nn(seq, p.sodium_mm, p.oligo_nm)
    notes = [
        f"Nearest-neighbour Tm assumes {p.sodium_mm:g} mM Na+ and {p.oligo_nm:g} nM primer, "
        "no Mg2+ and no DMSO; other tools (Primer3, polymerase vendors) use other salt "
        "corrections and can differ by a few degrees.",
    ]
    if len(seq) < 14:
        notes.append("Under 14 bases the Wallace rule is the usual estimate.")
    return SequenceResult(
        operation=p.operation, kind=kind, length=len(seq), magnitude=tm, unit="°C",
        counts=_counts(seq),
        rows=[Row(name="tm_nearest_neighbour", magnitude=tm, unit="°C"),
              Row(name="tm_wallace", magnitude=wallace, unit="°C"),
              Row(name="tm_gc", magnitude=basic, unit="°C"),
              Row(name="delta_h", magnitude=dh, unit="kcal/mol"),
              Row(name="delta_s", magnitude=ds, unit="cal/(K mol)"),
              Row(name="gc_percent", magnitude=100 * gc / len(seq), unit="%")],
        steps=[f"Wallace: 2 x (A+T) + 4 x (G+C) = 2 x {at} + 4 x {gc} = {wallace} °C",
               f"GC formula: 64.9 + 41 x ({gc} - 16.4) / {len(seq)} = {basic:.2f} °C",
               f"Nearest neighbour: dH = {dh:.1f} kcal/mol, dS = {ds:.2f} cal/(K mol) "
               f"with Na+; Tm = dH / (dS + R ln(C/4)) - 273.15 = {tm:.2f} °C"],
        notes=notes,
        source="SantaLucia 1998 (PNAS 95:1460) unified parameters and salt correction; "
        "Wallace rule; Marmur-Doty GC formula",
    )  # fmt: skip


# ------------------------------------------------------------------ verification

# The standard code written per amino acid, independent of the TCAG string above.
_BY_AMINO_ACID = {
    "F": "TTT TTC", "L": "TTA TTG CTT CTC CTA CTG", "I": "ATT ATC ATA", "M": "ATG",
    "V": "GTT GTC GTA GTG", "S": "TCT TCC TCA TCG AGT AGC", "P": "CCT CCC CCA CCG",
    "T": "ACT ACC ACA ACG", "A": "GCT GCC GCA GCG", "Y": "TAT TAC", "*": "TAA TAG TGA",
    "H": "CAT CAC", "Q": "CAA CAG", "N": "AAT AAC", "K": "AAA AAG", "D": "GAT GAC",
    "E": "GAA GAG", "C": "TGT TGC", "W": "TGG", "R": "CGT CGC CGA CGG AGA AGG",
    "G": "GGT GGC GGA GGG",
}  # fmt: skip
_CODON = {codon: aa for aa, codons in _BY_AMINO_ACID.items() for codon in codons.split()}
_PAIR = {"A": "T", "T": "A", "C": "G", "G": "C", "U": "A"}


class VerifyInput(BaseModel):
    request: SequenceInput
    computed: SequenceResult


def _row(r: SequenceResult, name: str) -> float:
    return next(x.magnitude for x in r.rows if x.name == name)


def _retranslate(seq: str, frame: int) -> str:
    s = seq.replace("U", "T")
    if frame < 0:
        s = "".join(_PAIR.get(b, "N") for b in reversed(s))
    s = s[abs(frame) - 1 :]
    return "".join(_CODON.get(s[i : i + 3], "X") for i in range(0, len(s) - 2, 3))


def _total_formula_mass(seq: str, residues: dict[str, str], extra: dict[str, int]) -> Fraction:
    atoms: Counter[str] = Counter(extra)
    for b in seq:
        for e, n in chem.recount(residues[b]).items():
            atoms[e] += n
    return chem.molar_mass_of({e: n for e, n in atoms.items() if n})


def verify(params: VerifyInput) -> Verification:
    p, r = params.request, params.computed
    seq = clean(p.sequence)
    tol = Tolerance(relative=1e-9, absolute=1e-9)
    checks: list[Check] = [check("length", len(seq), r.length, Tolerance())]
    conditions: dict[str, bool] = {}
    op = p.operation
    if op == "gc_content":
        gc = seq.count("G") + seq.count("C") + seq.count("S")
        known = sum(seq.count(b) for b in "ACGTUSW")
        checks.append(check("GC percent", Fraction(100 * gc, known), r.magnitude or 0, tol))
    elif op == "reverse_complement":
        out = r.sequence or ""
        pairs = len(out) == len(seq) and all(
            a not in _PAIR or _PAIR[a] == b or (a, b) == ("A", "U")
            for a, b in zip(seq, reversed(out), strict=True)
        )
        conditions["each base pairs with its partner"] = pairs
        conditions["reverse complement twice gives the sequence"] = reverse_complement(out) == seq
    elif op == "transcribe":
        out = r.sequence or ""
        conditions["T replaced by U, nothing else"] = (
            out.replace("U", "T") == seq and "T" not in out
        )
    elif op == "translate":
        expected = _retranslate(seq, p.frame)
        if p.to_stop and "*" in expected:
            expected = expected[: expected.index("*")]
        conditions["same protein with a per-amino-acid codon table"] = expected == r.sequence
    elif op == "orfs":
        for o in r.orfs:
            frame_seq = _retranslate(seq, o.frame)
            conditions[f"ORF {o.frame}:{o.start} has no inner stop and starts with M"] = (
                o.protein.startswith("M") and "*" not in o.protein and o.protein in frame_seq
                and frame_seq[frame_seq.index(o.protein) + len(o.protein):][:1] == "*"
            )  # fmt: skip
            checks.append(check(f"ORF {o.frame}:{o.start} span", abs(o.end - o.start) + 1,
                                3 * (o.length_aa + 1), Tolerance()))  # fmt: skip
    elif op == "molecular_weight":
        if r.kind == "protein":
            mw = _total_formula_mass(seq, AA_RESIDUES, {"H": 2, "O": 1})
        else:
            residues = RNA_RESIDUES if r.kind == "rna" else DNA_RESIDUES
            # minus HPO3 plus H2O: one H more, P and two O less
            mw = _total_formula_mass(seq, residues, {"H": 1, "P": -1, "O": -2})
            if p.double_stranded:
                partner = "".join(_PAIR[b] if r.kind != "rna" or b != "A" else "U"
                                  for b in reversed(seq))  # fmt: skip
                mw += _total_formula_mass(partner, residues, {"H": 1, "P": -1, "O": -2})
        checks.append(check("molecular weight from the total formula", mw,
                            r.magnitude or 0, Tolerance(relative=1e-12)))  # fmt: skip
    elif op == "tm":
        partner = "".join(_PAIR[b] for b in reversed(seq))
        dh, _, _ = nearest_neighbour(partner)
        checks.append(check("dH on the complementary strand", exact(dh), _row(r, "delta_h"), tol))
        at = sum(seq.count(b) for b in "AT")
        checks.append(check("Wallace", 2 * at + 4 * (len(seq) - at), _row(r, "tm_wallace"), tol))
        ds = _row(r, "delta_s")
        sym = seq == partner
        ct = p.oligo_nm * 1e-9 / (1 if sym else 4)
        back = _row(r, "delta_h") * 1000 / ((r.magnitude or 0) + 273.15) - R_CAL * math.log(ct)
        checks.append(check("dS back from Tm", ds, back, Tolerance(relative=1e-9)))
    return verification(
        checks,
        "recounted with str.count, codon table written per amino acid, molecular weight "
        "from the total formula, nearest-neighbour sums on the complementary strand",
        conditions=conditions,
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "bio.sequence",
        description="DNA, RNA or protein sequence: GC content, reverse complement, "
        "transcription, translation, ORFs, molecular weight, primer Tm.",
    )(compute)
    registry.tool(
        "bio.verify",
        description="Recompute a bio.sequence result with a different method.",
        kind="validated",
    )(verify)
