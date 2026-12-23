# syntax=docker/dockerfile:1.7
# The wall server: server.py alone (no idle watcher, menu bar or probes), serving config/wall.json for the LAN-only
# wall.ops.markcheli.com (MCheli/homelab-k8s apps/ambient-wall). README "Wall server".
# Versions looked up at the source on 2026-12-23: debian trixie-20261218-slim (Docker Hub; Trivy 0.76.2: no fixable
# HIGH/CRITICAL, while python:3.15.3-slim carries setuptools 70.3.0, CVE-2025-47273), CPython 3.15.3 as uv's managed
# build (python-build-standalone, the .python-version series), uv 0.14.0 (PyPI; image digest from
# ghcr.io/astral-sh/uv). Bump the two debian digests together.

FROM debian:trixie-20261218-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979 AS deps
ENV UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PYTHON_PREFERENCE=only-managed \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv python install 3.15.3 \
    && uv sync --frozen --no-dev --no-install-project --python 3.15.3

FROM debian:trixie-20261218-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
ARG GIT_SHA=""
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    AMBIENT_COMMIT=$GIT_SHA \
    AMBIENT_HOST=0.0.0.0 \
    AMBIENT_PORT=8765 \
    AMBIENT_CONFIG=config/wall.json \
    AMBIENT_STATE_DIR=/tmp/ambient-state \
    AMBIENT_METRICS_DIR=/tmp/ambient-metrics
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=deps /opt/python /opt/python
COPY --from=deps /opt/venv /opt/venv
WORKDIR /app
COPY server.py ambient_state.py probe-metrics.sh VERSION ./
COPY config/ ./config/
COPY web/ ./web/
USER 10001:10001
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=4).read()"]
CMD ["python", "server.py"]
