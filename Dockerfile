# ——— base image: Python 3.12 + uv ———
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /bot

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates gosu coreutils \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# python deps
COPY pyproject.toml uv.lock ./
RUN uv venv .venv && uv sync --frozen --no-dev

COPY . /bot

RUN mkdir -p /bot/state

# Environment
ENV PYTHONUNBUFFERED=1 \
    PATH="/bot/.venv/bin:$PATH" \
    PYTHONPATH="/bot/src" \
    HOME="/bot" \
    STATE_DIR="/bot/state" \
    FALLBACK_UID="65534" \
    FALLBACK_GID="65534"

# Entrypoint
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
