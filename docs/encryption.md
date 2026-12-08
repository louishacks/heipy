# Encryption in transit and at rest

Peritus encrypts data on every network link and in every file that holds a person's
values, with standard tools only: TLS for transport, Fernet (`cryptography`) for the one
kind of file that needs it. The model call itself is outside this scope: the prompt is
readable by the model provider, as it must be (see [privacy.md](privacy.md)).

## In transit

| Link | How it is protected |
| --- | --- |
| Browser ↔ API | TLS at the reverse proxy (see [deployment-security.md](deployment-security.md)). Every response carries `Strict-Transport-Security: max-age=31536000`; browsers ignore it on plain `http://localhost`, so local use is unaffected. |
| API ↔ model provider | `MODEL_BASE_URL` must be `https://`; plain `http://` is refused except for this machine (`localhost`, `127.0.0.1`, `::1`). The Anthropic adapter uses the SDK's HTTPS endpoint. |
| API ↔ Redis (shared rate limits) | `PERITUS_API_RATE_LIMIT_REDIS_URL` must be `rediss://` (TLS), except `redis://localhost` or a `unix://` socket. Keys hold only hashed client ids anyway. |
| Swiss data (SNB API, BFS) | Fixed `https://` endpoints in the code; redirects are not followed. The MCP servers run as local processes over stdio and call the same public HTTPS APIs. |
| Share links | The token sits in the URL fragment, which browsers never send to the server. |

The check lives in `peritus.config.require_tls` and runs at startup, so a misconfigured
deployment fails before serving anything.

## At rest

First rule: store less. What Peritus keeps on disk:

| Data | Personal values? | Treatment |
| --- | --- | --- |
| Uploaded files (CSV, PDF) | yes | Read in memory, never written by Peritus. Mount the temporary directory as tmpfs (large uploads may be spooled there by the web server). |
| Run traces (`PERITUS_TRACES_DIR`, `peritus run --trace`) | yes | Off by default in the API. Encrypted when `PERITUS_TRACES_KEY` is set (`*.json.enc`); the API refuses `PERITUS_API_KEEP_TRACES` without that key. |
| Cache of live data | no (public statistics) | Memory only. |
| Rate-limit counters | no (hashed client id) | Memory or Redis, expire after a minute. |
| Model usage ledger (`MODEL_USAGE_LEDGER`) | no (time, model, tokens, cost) | Plain JSONL. |
| Recordings, benchmark results | no (public data) | Plain files in the repository. |
| Logs | no (no request content) | Wherever the host sends stderr. |

Anything else on the host (backups, swap, the reverse proxy's logs) is covered by full-disk
or volume encryption, which every Swiss hosting provider offers: turn it on rather than
add application-level encryption to files that hold no personal data.

### Traces key

```sh
uv run peritus keygen                 # prints a new key
export PERITUS_TRACES_KEY=...         # host secret store or a .env readable only by the service
uv run peritus decrypt traces/20261208T190000-swiss-vat-1a2b3c4d.json.enc
```

Keep the key away from the traces it protects. Losing it makes old traces unreadable,
which is acceptable for debugging data. To rotate, set a new key; old files stay readable
only with the old one.
