# The image for Railway's services (docs/adr/0012, 0013): the API and the eval job.
# Stage `check` runs the T2 gate: a red commit fails the build and the live deploy stays.
FROM python:3.12-slim-bookworm AS base
ENV PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_NO_CACHE=1 \
    HF_HOME=/app/.hf PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir uv==0.13.13
WORKDIR /app

FROM base AS check
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-install-project
COPY . .
RUN uv sync --locked && gate --tier T2 && touch /gate-passed

# Runtime dependencies only; the e5 model is baked in so the first request downloads nothing.
FROM base
COPY --from=check /gate-passed /gate-passed
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY data/corpus ./data/corpus
COPY data/golden ./data/golden
COPY experiments ./experiments
RUN uv sync --locked --no-dev \
    && python -c "from sentence_transformers import SentenceTransformer as S; S('intfloat/multilingual-e5-small')"

# Run unprivileged. Caches and runs live under /app/state: the eval service mounts its volume
# there (started as root only to hand the volume to `app`, then drops privileges).
RUN useradd --create-home --uid 10001 app \
    && mkdir -p state/cache state/runs && chown -R app state \
    && ln -s state/cache .cache && ln -s state/runs runs
ENV HF_HUB_OFFLINE=1
USER app

# The API: build the grid's missing indexes (idempotent), then serve on Railway's $PORT.
CMD ["/bin/sh", "-c", "ragbench index-grid experiments/grid.yaml && exec uvicorn ragbench.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
