# Swiss data through MCP

Peritus does not reimplement Swiss data APIs. It calls existing MCP servers, run locally
over stdio at a pinned version:

| Server | Version | Data |
|---|---|---|
| [`swiss-statistics-mcp`](https://github.com/malkreide/swiss-statistics-mcp) | 0.9.0 | BFS STAT-TAB (PxWeb) tables, communes, price indices |
| [`swiss-snb-mcp`](https://pypi.org/project/swiss-snb-mcp/) | 0.5.0 | SNB data portal cubes: exchange rates, balance sheet, other cubes |

Both are MIT-licensed. Install them with the optional extra:

```bash
pip install 'peritus[swissdata]'   # or: uv sync --extra swissdata
```

Peritus refuses to start a server whose installed version differs from the pin.

## How a skill gets data

Skills never call an MCP server. A registered tool (for example `bfs.population`) calls
one MCP tool through `McpGateway` (`src/peritus/tools/gateway.py`), checks the reply,
normalises it and attaches a `Source` (URL, institution, dataset id, retrieval date,
period, units, licence). Its values are labelled `retrieved`; anything derived from them
is computed by another tool and labelled `computed`.

The server subprocess receives only the default safe environment variables of the MCP SDK
(PATH, HOME, ...). Model keys in `.env` are not passed to it.

## Live, record and replay

| `PERITUS_MCP_MODE` | Behaviour |
|---|---|
| `live` (default) | Call the server. |
| `record` | Call the server and save the reply. |
| `replay` | Never start a server: answer from recordings, or fail with a clear error. |

Recordings are JSON files under `recordings/<server>/<tool>-<key>.json` (or
`PERITUS_RECORDINGS_DIR`), where the key is a hash of the server, the tool and the
arguments. Each file stores the server version, the arguments, the time of the call and
the reply. The time of the call becomes the `retrieved_at` of the source, also in replay.

Tests and benchmarks run in `replay`, so they are offline and reproducible. To refresh a
recording, run the same request with `PERITUS_MCP_MODE=record`.

## Tools

| Tool | MCP call | Notes |
|---|---|---|
| `bfs.population` | `swiss_statistics.bfs_population` (breakdown `total`) | BFS table px-x-0102010000_101, permanent resident population, Switzerland or one canton, 2010 to the latest year; filtered to the requested years. Missing values are dropped and reported as gaps, never filled in. |
| `snb.cpi_monthly` | `swiss_snb.snb_get_cube_data` (cube `plkopr`) | Monthly CPI level ("Landesindex"), fetched in two-year windows. Annual inflation is then computed by `stats.annual_average_change` (change of the annual average). |
| `snb.exchange_rates_annual` | `swiss_snb.snb_get_annual_exchange_rates` (cube `devkua`) | Annual average rate in CHF per 1 or per 100 units. |

## Server behaviour found in live runs (2026-12-07)

- Both servers report failures inside a successful MCP reply (`is_error` is false): BFS in
  `error`/`hint`, SNB as text starting with "Error". The tools check for both.
- BFS STAT-TAB often times out (25 s) on the first, uncached query; a retry works. The
  population step retries up to three times.
- `bfs_search_tables` returns no matches for any keyword; the BFS catalogue in this server has
  no datasets for prices, national accounts or money (themes 04, 05, 12). CPI therefore comes
  from the SNB portal, which republishes the BFS index.
- `snb_get_cube_data` has no dimension filter and cuts its JSON at 8000 characters, so
  long ranges come back as invalid JSON. Peritus asks for two-year windows and fails clearly
  if a reply is still truncated. GDP (cube `gdpap`, 30 series) never fits.
- swiss-snb-mcp validates inputs in strict mode and rejects `"lang": "de"`; Peritus does
  not send `lang` and uses the server's default (German labels).
- Neither server provides unemployment figures.

Computed annual inflation for 2020-2024, rounded to one decimal, matches the figures
published by the BFS (-0.7, 0.6, 2.8, 2.1 and 1.1 %).

## Licences of the data

- BFS: free use, the source must be cited, commercial use requires permission
  ([terms of use](https://www.bfs.admin.ch/bfs/en/home/fso/swiss-federal-statistical-office/terms-of-use.html)).
- SNB: see the terms of the SNB data portal for each cube.
