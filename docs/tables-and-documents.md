# Tables and documents: Excel, CSV and PDF

Three libraries, each behind a deterministic tool: DuckDB answers questions about tables,
openpyxl reads Excel files, pdfplumber reads PDFs. The model never writes a query or code:
it names an operation and copies column names or amounts, Python checks them and computes.

## Questions about a table (`csv-data-analyzer`)

Operations of `tables.analyze`:

| Operation | Inputs (besides the table) | Result |
|---|---|---|
| `profile` | - | Column types, statistics, missing values, duplicates, correlations |
| `totals` | `value_column`, `aggregate` (sum, count, mean, min, max), `group_by` (up to 3 columns), `period` (month, quarter, year) of `date_column`, `filters` (up to 5), `top` | One line per group, the overall value, rows kept and rows without a number |
| `duplicates` | `columns` (empty: whole rows) | Groups of equal rows with their line numbers |
| `compare` | `other_text` (second file), `key_columns`, `columns` | Keys only in one file, changed cells, unchanged rows |

How it stays safe and exact:

- **No SQL from the model.** Column names are matched against the header (exactly, then
  ignoring case, spaces and accents) and an unknown name is refused with the list of
  columns. In the SQL, columns are only called `c0`, `g0`, `v`... and every filter value is a
  bound parameter, so neither a header nor a cell can change the query.
- **Swiss numbers, no inflated values.** Each column is read with the rules of
  `tools.data` (1'234.50, decimal commas, 31.12.2026, `120.00-` from bank exports). A value
  written in the other convention (`300,00` in a column of `1'250.50`) is not a number:
  it is left out and counted, never read as 30000.
- **Exact sums.** Amounts are summed as `DECIMAL(38, 10)`.
- **Sandbox.** DuckDB runs in a worker process (`peritus.sandbox`) killed after 30 s, with a
  capped address space (POSIX), its own memory limit, no file system or network
  (`enable_external_access = false`, no extensions) and a locked configuration.
- **Independent recount.** `tables.verify` filters, adds up and matches keys again in plain
  Python, without DuckDB; the run fails if the two disagree.
- **Nothing silent.** Rows without a number or a date, groups that differ only by case,
  repeated keys and truncation are reported as warnings.

A question about an uploaded file ("total par client") works like this: Python reads the
file and puts it whole into `text`; the model reads only the question, the header and the
first five rows, and names the operation and the columns. A 10,000-row file costs the same
tokens as a 5-row one and never leaves the server except for those rows. Without a question,
Python alone profiles the file.

## Excel (`peritus.readers`, extra `tables`)

An .xlsx or .xlsm file is read with openpyxl in read-only mode, from the values Excel saved:
formulas are not computed again (a formula never opened in Excel reads as empty), macros
and external links are never read. Before any XML is parsed, the zip is checked: at most
10,000 parts, 200 MB unpacked, and no part compressed more than 200 times. The first visible
sheet with data is read (or `sheet`); its first non-empty row is the header. Dates become
2026-01-31, numbers keep a decimal point and no thousands mark. Old .xls files are refused.

An uploaded sheet reaches any skill that reads CSV (`documents: {csv: text}`), for example
`accounting-export-summary`. On the command line, `path` may name an .xlsx file in the data
directory.

## PDF (`peritus.readers`, extra `documents`)

pdfplumber extracts the text layer of each page and the tables drawn with ruling lines, in
the same worker (30 s, 1 GB). Scripts, forms, attachments and images are ignored; nothing is
rendered. 50 pages and 2 million characters at most; a scan without text is refused (no
OCR). This replaces pypdf and gives PDF parsing the per-request time limit it lacked.

- The tables of a PDF (a bank statement continued over pages: the tables sharing the most
  common header are joined) reach CSV skills like an Excel sheet.
- `invoice-check`: the model reads the invoice text and fills date, subtotal, VAT lines,
  total, line amounts, UID and IBAN, each with the page where it was found; the person
  confirms. `checks.invoice` then checks the VAT rates in force on that date (LTVA art. 25),
  VAT = taxable amount x rate, the subtotal and VAT totals, subtotal + VAT = total, the line
  amounts, the UID check digit (and the MWST/TVA/IVA suffix when VAT is charged, art. 26) and
  the IBAN (QR-IBAN recognised).
- `payslip-check`: gross, AHV/IV/EO and ALV deductions, other deductions, allowances and
  net. `checks.payslip` recomputes AHV/IV/EO (5.3 %) and ALV (1.1 % up to one twelfth of
  CHF 148,200) at the rates of the year (`tools.payroll`) and gross - deductions +
  allowances + expenses = net. BVG, NBU, KTG and withholding tax depend on the employer's
  plans and the canton: they are listed, not checked.

Both checks accept a difference of up to 5 centimes and say, for every check, what was
expected and what was found. Both skills are offered only when the request mentions a PDF
(an upload is announced to the model as `Document 'x.pdf' (pdf)`), so they never compete
with `swiss-vat` or `swiss-payroll` for a question without a document.

## Limits

- The second file of a comparison is pasted in the Playground (one upload per request).
- PDF tables without ruling lines are not detected; such statements still reach the model
  as text.
- One worker reads files at a time: a slow file holds the next upload until it is stopped.
