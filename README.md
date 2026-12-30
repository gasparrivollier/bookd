# Bookd

A web app to log, rate and review the books you read, in the spirit of Letterboxd but for books.

Status: first version built (v1 plan complete). Design: `docs/superpowers/specs/2026-12-29-bookd-design.md`; plan: `docs/superpowers/plans/2026-12-29-bookd-v1.md`; deployment: `docs/deployment.md`.

## Development

```bash
podman compose up -d          # Postgres on localhost:5433
uv sync
uv run alembic upgrade head   # once the schema exists
uv run uvicorn bookd.main:create_app --factory --reload
uv run pytest                 # needs the Postgres above; uses a separate bookd_test database
uv run ruff check . && uv run ruff format --check .
```

End-to-end tests: `cd e2e && npm ci && npx playwright install chromium && npm test` (needs the Postgres above).
