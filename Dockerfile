# The API image for the hosted deploy (docs/adr/0012-hosted-api-on-railway.md).
# Runtime dependencies only; the e5 model is baked in so the first request downloads nothing.
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_NO_CACHE=1 \
    HF_HOME=/app/.hf PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir uv==0.13.13
WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY data/corpus ./data/corpus
COPY data/golden ./data/golden
COPY experiments ./experiments
RUN uv sync --locked --no-dev \
    && python -c "from sentence_transformers import SentenceTransformer as S; S('intfloat/multilingual-e5-small')"

# Run unprivileged; the app writes only its caches and runs (HF loads the baked model offline).
RUN useradd --create-home --uid 10001 app && mkdir .cache runs && chown app .cache runs
ENV HF_HUB_OFFLINE=1
USER app

# Build the grid's missing indexes (idempotent), then serve on Railway's $PORT.
CMD ["/bin/sh", "-c", "ragbench index-grid experiments/grid.yaml && exec uvicorn ragbench.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
