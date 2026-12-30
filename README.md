# Bookd

A web app to log, rate and review the books you read, in the spirit of Letterboxd but for books.

Status: idea stage, nothing built yet.

## Development

```bash
podman compose up -d          # Postgres on localhost:5433
uv sync
uv run alembic upgrade head   # once the schema exists
uv run uvicorn bookd.main:create_app --factory --reload
uv run pytest                 # needs the Postgres above; uses a separate bookd_test database
uv run ruff check . && uv run ruff format --check .
```
