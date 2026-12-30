# Litterato

A web app to log, rate and review the books you read, in the spirit of Letterboxd but for books.

Live at https://litterato.com. The code, Python package and container image keep the original working name `bookd`.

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

## License

The code is free software under the [MIT License](LICENSE): you can run it on your own server, change it and reuse it. See `docs/deployment.md` to host your own copy.

The name "Litterato", its logo and the `litterato.com` domain are not covered by the license: please use your own name and logo for your own deployment.
