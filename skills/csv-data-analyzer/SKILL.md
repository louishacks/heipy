---
name: csv-data-analyzer
description: Ask questions of a CSV or Excel table, deterministically - profile (column types, statistics, missing values, duplicates, correlations), totals per client, category, month, quarter or year (sum, count, mean, min, max, with filters), duplicate rows, and the comparison of two files by key. Understands Swiss formats (semicolons, decimal commas, 1'234.50, 31.12.2026). Use when someone wants to check, sum up or compare a file or a table; for the inflows, outflows and net of a bank or accounting export, use accounting-export-summary.
license: Apache-2.0
metadata:
  title: CSV and Excel Analyzer
  version: "0.2.0"
  category: data
  level: workflow
  keywords: "fichier CSV Excel classeur tableau données colonnes lignes analyse totaux somme total par client par mois doublons comparer, Datei Excel Tabelle Daten Spalten Zeilen analysieren Summe Total pro Kunde pro Monat Duplikate doppelt vergleichen, file Excel tabella dati colonne righe analizza somma totale per cliente per mese duplicati doppioni confronta, spreadsheet table data columns rows totals duplicates compare"
---

# CSV and Excel Analyzer

The table is read and computed by Python; you never write a query or code. Only files
inside the data directory (`HEIPY_DATA_DIR`, default: the working directory) with a .csv,
.tsv, .txt, .xlsx or .xlsm suffix are read. An Excel sheet is read from the values Excel
saved: formulas are not computed again and macros are never run.

Operations (`operation`):

- `profile`: shape, column types, statistics, missing values, duplicates, correlations.
- `totals`: `aggregate` (sum, count, mean, min, max) of `value_column`, per `group_by`
  columns and/or per `period` (month, quarter, year) of a date column, after `filters`.
- `duplicates`: rows with the same values in `columns` (all columns when empty).
- `compare`: a second file (`other_text`) matched to the first by `key_columns`.

Column names are copied from the table's header, as written. When you explain a result:

1. Quote counts, totals and groups exactly as given. Never estimate values that are not
   in the result, and never describe rows you have not been shown.
2. Say what was computed (the `method`), then the main figures.
3. Report every warning (rows without a number, rows without a date, groups that differ
   only by case, truncation, repeated keys).
4. For a profile, mention the strongest correlations, if any, and say that a correlation
   does not show a cause.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: four to eight sentences.
