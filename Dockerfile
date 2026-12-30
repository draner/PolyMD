# syntax=docker/dockerfile:1

# Lightweight Python-only runtime for PolyMD (no Node.js or Chromium).
# See docs/adr/0003-precompiled-marp-slides-with-ci-workflows.md.

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

ARG INSTALL_POSTGRES=false

COPY pyproject.toml uv.lock README.md ./

RUN if [ "${INSTALL_POSTGRES}" = "true" ]; then \
      uv sync --frozen --no-dev --no-install-project --extra postgres; \
    else \
      uv sync --frozen --no-dev --no-install-project; \
    fi

COPY src ./src

RUN if [ "${INSTALL_POSTGRES}" = "true" ]; then \
      uv sync --frozen --no-dev --extra postgres; \
    else \
      uv sync --frozen --no-dev; \
    fi


FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:${PATH}" \
    POLYMD_CONFIG=/app/polymd.yaml \
    HOST=0.0.0.0 \
    PORT=8000 \
    ENV=production

# Install only the Git client and CA certificates required for HTTPS course clones.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 polymd \
    && useradd --system --uid 10001 --gid polymd --home-dir /app --shell /usr/sbin/nologin polymd

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY alembic.ini /app/alembic.ini
COPY entrypoint.sh /app/entrypoint.sh

RUN chmod 755 /app/entrypoint.sh \
    && mkdir -p /app/data_persist \
    && chown -R polymd:polymd /app/data_persist

VOLUME ["/app/data_persist"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).read()" || exit 1

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["polymd", "serve", "--host", "0.0.0.0", "--port", "8000"]
