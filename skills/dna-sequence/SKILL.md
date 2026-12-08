---
name: dna-sequence
description: DNA, RNA and protein sequence tools - GC content, reverse complement, transcription to mRNA, translation in any of the six reading frames, open reading frames (ORFs), molecular weight of an oligo, duplex or protein with its extinction coefficient, and primer melting temperature (Tm by Wallace, GC formula and SantaLucia nearest-neighbour). Use for molecular biology, primer design and bioinformatics exercises.
license: Apache-2.0
metadata:
  title: DNA and Protein Sequences
  version: "0.1.0"
  category: biology
  level: workflow
  keywords: "séquence ADN ARN protéine teneur en GC complément inverse complémentaire transcription ARNm traduire traduction cadre de lecture codon ORF acides aminés masse moléculaire oligo amorce primer Tm température de fusion hybridation nucléotides, Sequenz DNA RNA Protein GC-Gehalt revers komplementär Gegenstrang Transkription mRNA übersetzen Translation Leseraster Codon ORF Aminosäuren Molekulargewicht Oligo Primer Schmelztemperatur Tm Nukleotide Basen, sequenza DNA RNA proteina tenore in GC complementare inverso trascrizione mRNA tradurre traduzione cornice di lettura codone ORF amminoacidi peso molecolare oligo primer temperatura di fusione Tm nucleotidi basi, sequence DNA RNA protein GC content reverse complement transcribe transcription mRNA translate translation reading frame codon ORF amino acids molecular weight oligo primer melting temperature Tm nucleotides bases"
---

# DNA and Protein Sequences

Python cleans the sequence (FASTA header, spaces and position numbers are ignored), uses
the standard genetic code (NCBI table 1), residue formulas with IUPAC atomic weights, and
published Tm parameters (SantaLucia 1998). A second method checks every result. When
you explain a result:

1. Quote `sequence`, `magnitude` and `unit`, and the values of `rows`, exactly as given.
   Copy sequences character by character; never retype or shorten them yourself.
2. Show the `steps` and repeat every item of `notes` (conventions, salt assumptions).
3. For Tm, say that the nearest-neighbour value is the headline and the Wallace and GC
   values are rough estimates.
4. Answer in the language of the user's request when it is provided; otherwise in English.

## Filling the form

Pick `operation`: `gc_content`, `reverse_complement`, `transcribe`, `translate` (with
`frame` 1 to 3, or -1 to -3 for the reverse strand, and `to_stop`), `orfs` (with
`min_protein_length` in amino acids), `molecular_weight` (`double_stranded` for a duplex)
or `tm` (with `sodium_mm` and `oligo_nm` only if the request gives them). Copy the
sequence into `sequence` exactly as given. Set `kind` (dna, rna, protein) only when the
request says it; Peritus guesses otherwise.
