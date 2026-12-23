# syntax=docker/dockerfile:1.7
# The wall server: server.py alone (no idle watcher, menu bar or probes), serving config/wall.json for the LAN-only
# wall.ops.markcheli.com (MCheli/homelab-k8s apps/ambient-wall). README "Wall server".
# Versions looked up at the source on 2026-12-23: python 3.15.3-slim (Docker Hub, the 3.15-slim digest),
# uv 0.14.0 (PyPI; image digest from ghcr.io/astral-sh/uv). Bump the two python digests together.

FROM python:3.15.3-slim@sha256:614f36057c9e5cc2d5e0f537d9e6986170e27bc010d05aefe969ab3e11da9f5f AS deps
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=/usr/local/bin/python3.15 \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
WORKDIR /build
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

FROM python:3.15.3-slim@sha256:614f36057c9e5cc2d5e0f537d9e6986170e27bc010d05aefe969ab3e11da9f5f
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
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && (python -m pip uninstall -y pip setuptools wheel || true) \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=deps /opt/venv /opt/venv
WORKDIR /app
COPY server.py ambient_state.py probe-metrics.sh VERSION ./
COPY config/ ./config/
COPY web/ ./web/
USER 10001:10001
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8765/healthz', headers={'Host': '127.0.0.1:8765'}), timeout=4).read()"]
CMD ["python", "server.py"]
