# Deploying the API securely

The defaults suit local use: no API key, generous rate limits. Before exposing the API or
the Playground on the internet, go through this list. A ready-made setup for Infomaniak that
applies it is in [deploy-infomaniak.md](deploy-infomaniak.md).

## Settings

All optional, read from the environment or `.env` (see `.env.example`).

| Variable | Default | Effect |
|---|---|---|
| `HEIPY_API_KEYS` | empty (no auth) | Comma-separated keys, 24 characters or more. When set, every route except `/`, `/static/*`, `/health`, `/privacy`, the server-rendered pages (`/{lang}/*`, `/embed/*`, `/sitemap.xml`, `/robots.txt`) and the API docs needs `Authorization: Bearer <key>` or `X-API-Key: <key>`. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. |
| `HEIPY_API_RATE_LIMIT` | 120 | Requests per minute per client on API routes. 0 disables. |
| `HEIPY_API_MODEL_RATE_LIMIT` | 10 | Requests per minute per client on `/prefill*` (model calls). 0 disables. |
| `HEIPY_API_RUN_RATE_LIMIT` | 30 | When a model is configured: requests per minute per client on `/skills/{name}/run` and `/share/open`, which call it for explanations. |
| `HEIPY_API_PUBLIC_RATE_LIMIT` | 600 | Requests per minute per client on public routes (Playground files, health). |
| `HEIPY_API_MAX_BODY_BYTES` | 11534336 (11 MB) | Larger requests get 413. |
| `HEIPY_API_RATE_LIMIT_REDIS_URL` | empty (in memory) | Share rate limits between workers and instances through Redis (`uv sync --extra redis`). Fixed one-minute windows; if Redis cannot be reached, requests are let through and a `rate_limit.backend_error` event is logged. The URL must be `rediss://` (TLS) unless Redis is on this machine; it may hold a password and is never shown. |
| `HEIPY_API_KEEP_TRACES` | off | When on, run traces (with the person's values) are written to `HEIPY_TRACES_DIR`. Leave off in production. |
| `HEIPY_API_CORS_ORIGINS` | empty | Browser origins allowed to call the API from another origin. Not needed when the Playground is served by the API itself. |
| `HEIPY_EMBED_ORIGINS` | empty | Sites allowed to frame `/embed/*` (the widget). See [web-pages.md](web-pages.md). |
| `HEIPY_API_PUBLIC_RUNS` | off | With keys set, the catalogue, runs, share links and calendar files work without a key (for public pages and widgets); such runs never call the model. |
| `HEIPY_PUBLIC_URL` | empty | Public address used in canonical links and the sitemap. |
| `MODEL_BUDGET` | empty | Spending cap for model calls. Set it on any public deployment with a paid model. |
| `MODEL_BUDGET_DAILY` | empty | Spending cap per UTC day, so one day of abuse cannot use up `MODEL_BUDGET`. |
| `HEIPY_OPERATOR`, `HEIPY_PRIVACY_CONTACT`, `HEIPY_HOSTING_LOCATION`, `MODEL_DATA_LOCATION` | empty | Declared by the operator and shown by `GET /privacy` (see [privacy.md](privacy.md)). |

A client is identified by its API key when keys are configured, otherwise by its address.

## Checklist for a public deployment

1. Host in Switzerland if you promise it in the privacy notice, including backups and
   the temporary directory. Mount the temporary directory as tmpfs so spooled uploads
   never reach a persistent disk.
2. Terminate TLS at a reverse proxy and redirect HTTP to HTTPS. The API already sends
   `Strict-Transport-Security`. Turn on disk or volume encryption on the host (see
   [encryption.md](encryption.md)).
3. Run uvicorn without access logs, and pass the proxy's address so rate limits see real
   clients:

   ```sh
   uv run --extra api --extra documents uvicorn heipy.api:app \
     --host 127.0.0.1 --port 8000 --no-access-log \
     --proxy-headers --forwarded-allow-ips=127.0.0.1
   ```

   The access log contains query strings (`/skills?q=...` holds the words a person
   searched) and client addresses. If the reverse proxy logs requests, configure it to
   log neither query strings nor bodies, and keep its logs only as long as needed for
   operations.
4. Run one worker, or set `HEIPY_API_RATE_LIMIT_REDIS_URL` (a Redis reachable only by
   the API, ideally in the same Swiss host), or limit at the reverse proxy: the default
   limits count per process.
5. Set `MODEL_BUDGET` and prices for any paid model. Choose a model provider whose
   processing location and retention match your privacy notice, and set
   `MODEL_DATA_LOCATION` accordingly.
6. Set `HEIPY_API_KEYS` for a private deployment. For an open, free service without
   accounts, leave it empty and rely on the rate limits and the budget cap.
7. Never set `HEIPY_API_KEEP_TRACES` in production; leave `HEIPY_TRACES_DIR` empty.
   If you must keep traces, the API requires `HEIPY_TRACES_KEY` and writes them encrypted.
8. Keep secrets in the host's secret store or a `.env` readable only by the service user,
   never in Git or in the frontend.
9. Publish the privacy notice ([privacy-notice.md](privacy-notice.md)) with the operator's
   details filled in.

## What the code guarantees

- Uploaded files are read in memory and discarded after the request; nothing in the
  package writes them to disk.
- The package logs no request content. Model keys are redacted from traces.
- Responses carry `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`,
  `Strict-Transport-Security: max-age=31536000` and a Content-Security-Policy
  limited to the server's own origin (not on `/docs` and `/redoc`, which load Swagger and
  ReDoc from a CDN).
- `GET /privacy` reports what the server keeps and where content goes, from the settings
  above.
