# The API image for the local stack (ADR 0016): `docker compose --profile app up --build`.
FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_NO_CACHE=1 \
    HF_HOME=/app/.hf PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir uv==0.13.13
WORKDIR /app

# Runtime dependencies only; the e5 model is baked in so the first request downloads nothing.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY data/corpus ./data/corpus
COPY data/golden ./data/golden
COPY experiments ./experiments
RUN uv sync --locked --no-dev \
    && python -c "from sentence_transformers import SentenceTransformer as S; S('intfloat/multilingual-e5-small')"

# Run unprivileged. Caches and runs live under /app/state, a named volume in the compose file.
RUN useradd --create-home --uid 10001 app \
    && mkdir -p state/cache state/runs && chown -R app state \
    && ln -s state/cache .cache && ln -s state/runs runs
ENV HF_HUB_OFFLINE=1
USER app
EXPOSE 8000

# Build the grid's missing indexes (idempotent), then serve. Compose publishes the port on
# 127.0.0.1 only: the API is reachable from this machine alone.
CMD ["/bin/sh", "-c", "ragbench index-grid experiments/grid.yaml && exec uvicorn ragbench.api:app --host 0.0.0.0 --port 8000"]
