---
name: csv-data-analyzer
description: Profile a CSV file deterministically - delimiter, column types, statistics, missing values, duplicates and correlations between numeric columns. Understands Swiss formats (semicolons, decimal commas, 1'234.50). Use when someone wants to understand or check a CSV file or table.
license: Apache-2.0
metadata:
  title: CSV Data Analyzer
  version: "0.1.0"
  category: data
  level: workflow
  keywords: "fichier CSV tableau données colonnes lignes analyse, Datei Tabelle Daten Spalten Zeilen analysieren, file tabella dati colonne righe analizza, spreadsheet table data columns rows"
---

# CSV Data Analyzer

The file is read and profiled by Python. Only files inside the data directory
(`PERITUS_DATA_DIR`, default: the working directory) with a .csv, .tsv or .txt suffix are
read. When you summarise a profile:

1. Quote counts and statistics exactly as given. Never estimate values that are not in
   the profile, and never describe rows you have not been shown.
2. Start with the shape: rows, columns and their types.
3. Report every warning (missing values, values that do not match the column type,
   duplicates, ragged rows, truncation).
4. Mention the strongest correlations between numeric columns, if any, and say that a
   correlation does not show a cause.
5. Answer in the language of the user's request when it is provided; otherwise in English.
6. Keep it short: four to eight sentences.
