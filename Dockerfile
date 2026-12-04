# Parc Ferme API (Track A, A6). Multi-stage, slim, non-root. Installs the `track-a` extra only
# (no lab, optim or dev) from uv.lock. Data (clean tables, FIA documents, the embedding model, the
# FastF1 cache) is never baked in: compose mounts ./data read-only at /app/data.
#
#   docker build -t parc-app .
#   docker run --rm -p 127.0.0.1:8000:8000 -v ./data:/app/data:ro parc-app

FROM ghcr.io/astral-sh/uv:python3.11-bookworm-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_HTTP_TIMEOUT=300
WORKDIR /app
COPY pyproject.toml uv.lock ./
# Dependencies only (the project is run from src/ via PYTHONPATH, so REPO_ROOT is /app).
RUN uv sync --frozen --no-install-project --extra track-a

FROM python:3.11-slim-bookworm AS runtime
RUN groupadd --system --gid 10001 parc \
 && useradd --system --uid 10001 --gid parc --home-dir /home/parc --create-home --shell /usr/sbin/nologin parc
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY src ./src
COPY config ./config
# Read by the API: PARC_DATA_ROOT, PARC_RULES_ROOT, PARC_MODEL_DIR, PARC_CACHE_ROOT,
# PARC_STRATEGY_CONFIG (parc.mcp.server.parse_args); PARC_RACES_DIR, PARC_API_METRICS (parc.api.app).
# PARC_LLM_BASE_URL and PARC_LLM_MODEL are the model endpoint: with either set, parc.api.app wires
# /api/ask to the agent (parc.api.app.env_ask_handler), lazily. The agent's tool server is a
# subprocess of this container that inherits every PARC_* variable and PYTHONPATH.
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PARC_DATA_ROOT=/app/data/clean \
    PARC_RULES_ROOT=/app/data/sources/fia \
    PARC_MODEL_DIR=/app/data/models/bge-small-en-v1.5 \
    PARC_CACHE_ROOT=/app/data/fastf1_cache \
    PARC_STRATEGY_CONFIG=/app/config/strategy.yaml \
    PARC_RACES_DIR=/app/config/races \
    PARC_LLM_BASE_URL=http://model:11434 \
    PARC_LLM_MODEL=qwen2.5:3b
USER parc
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]
CMD ["uvicorn", "parc.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
