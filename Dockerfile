# ——— base image: Python 3.12 + uv ———
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /bot

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
RUN uv venv .venv && uv sync --frozen --no-dev

COPY . /bot

RUN mkdir -p /bot/state && chown -R nobody:nogroup /bot/state

# Environment
ENV PYTHONUNBUFFERED=1 \
    PATH="/bot/.venv/bin:$PATH" \
    PYTHONPATH="/bot/src"

# Entrypoint
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && chown nobody:nogroup /entrypoint.sh

USER nobody
ENTRYPOINT ["/entrypoint.sh"]
