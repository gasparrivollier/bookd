FROM docker.io/library/python:3.13-slim
LABEL org.opencontainers.image.source="https://github.com/gasparrivollier/bookd"

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY alembic ./alembic
COPY bookd ./bookd

RUN useradd --system --uid 10001 bookd
USER bookd
EXPOSE 8000
# Migrate, then serve. The edge Caddy reaches this container as bookd-web:8000.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn bookd.main:create_app --factory --host 0.0.0.0 --port 8000"]
