# Peritus API image: FastAPI app, skills, Swiss data servers, no build tools at run time.
# Build: docker build -t peritus:local .   Run: see deploy/compose.yaml
ARG PYTHON_IMAGE=python:3.13-slim

FROM ${PYTHON_IMAGE} AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project \
      --extra api --extra documents --extra tables --extra redis --extra swissdata
COPY src ./src
RUN uv sync --locked --no-dev --no-editable \
      --extra api --extra documents --extra tables --extra redis --extra swissdata

FROM ${PYTHON_IMAGE}
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PERITUS_SKILLS_DIR=/app/skills \
    PERITUS_RECORDINGS_DIR=/app/recordings \
    PERITUS_BENCHMARKS_DIR=/app/benchmarks \
    MODEL_USAGE_LEDGER=/app/state/usage.jsonl
RUN useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin peritus
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY skills ./skills
COPY recordings ./recordings
COPY benchmarks ./benchmarks
RUN mkdir -p /app/state && chown peritus /app/state
USER peritus
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
# Access logs off: they would hold query strings and client addresses.
# Proxy headers trusted only from the compose network where Caddy runs.
CMD ["uvicorn", "peritus.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", \
     "--no-access-log", "--proxy-headers", "--forwarded-allow-ips", "172.30.0.0/24"]
