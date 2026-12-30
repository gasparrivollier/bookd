# Goodreads Import Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use checkbox syntax.

**Goal:** Import a Goodreads CSV export in the background, keep it out of every feed, and send books Open Library cannot match to a "Por vincular" inbox.

**Architecture:** `bookd/goodreads.py` parses the CSV into rows. `bookd/importer.py` runs a job row by row in a background thread (progress and resume state in an `import_jobs` table). Unmatched rows become local books (`GR<id>`) with `ShelfEntry.pending_link`; the inbox links them to catalog books. `ShelfEntry.imported` keeps imports out of the feed.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, HTMX, pytest, Playwright, stdlib `csv`, `threading`.

**Spec:** `docs/superpowers/specs/2026-12-30-goodreads-import-design.md`.

## Global Constraints
- File ≤ 5 MB, ≤ 5000 rows, columns `Title` and `Exclusive Shelf` required; Spanish error messages.
- `half_stars = My Rating × 2` (0 = none). `Exclusive Shelf`: read→read, currently-reading→reading, to-read→want; other shelves are skipped and counted.
- ISBN cells look like `="9780441172719"`; strip to digits/X. Review HTML → plain text, `<br>`→newline, max 5000.
- Existing shelf entries are never modified. Imported entries never reach any feed until the reader changes their state.
- Pause between catalog calls: 0.3 s (0 in tests). Catalog errors retry twice, then the row goes to the inbox.
- One active import per reader. Suite green after every task: `uv run pytest -q`, `ruff check`, `ruff format --check`. Migrations tested up, down, up and `alembic check`.

## Review Focus
- A CSV with BOM, CRLF, quoted commas and empty ISBNs parses.
- A huge or malformed upload returns a friendly 400/413-style message, never a 500.
- Importing the same file twice changes nothing the second time (all "ya estaban").
- Linking when the reader already owns the target book keeps the existing entry.
- Nobody can read or act on another reader's import or inbox (404).

### Task 1: Data model, feed exclusion
**Files:** Modify `bookd/models.py`, `bookd/shelf.py`, `bookd/social.py`; Create `alembic/versions/0004_goodreads_import.py`; Test `tests/test_import_model.py`.
**Interfaces:** Produces `ShelfEntry.imported: bool`, `ShelfEntry.pending_link: bool` (both default false) and `ImportJob(id, user_id, status, rows: JSON list, total, processed, shelf_read, shelf_reading, shelf_want, matched, pending, existing, skipped, error, created_at, finished_at)`; `status` in queued/running/done/failed.
- [ ] Failing tests: feed ignores imported entries for both kinds; `set_state` to a different state clears `imported`; `set_review` does not; deleting a user deletes their jobs.
- [ ] Implement, migration up/down/up + `alembic check`, suite, commit.

### Task 2: CSV parser
**Files:** Create `bookd/goodreads.py`; Test `tests/test_goodreads_parse.py`.
**Interfaces:** Produces `GoodreadsRow(goodreads_id, title, author, isbn13, isbn10, year, shelf, half_stars, read_on, added_on, review)`, `parse_export(raw: bytes) -> list[GoodreadsRow]` raising `ImportFileError(message_es)`, `clean_review(html) -> str | None`, `search_title(title) -> str` (drops the ` (Series, #n)` suffix and subtitle after `:`).
- [ ] Failing tests with a sample export (BOM, CRLF, quoted commas, `="isbn"`, rating 0, empty dates, HTML review, shelf `read`/`to-read`/`currently-reading`/custom), too many rows, too big, missing columns, not a CSV.
- [ ] Implement, suite, commit.

### Task 3: Catalog matching
**Files:** Modify `bookd/catalog.py`, `bookd/testing_catalog.py`, `tests/conftest.py`; Create `bookd/importer.py` (matching part); Test `tests/test_import_match.py`.
**Interfaces:** Produces `Catalog.by_isbn(isbn: str) -> BookHit | None`; `match_row(catalog, row) -> BookHit | None` (ISBN13, ISBN10, then title+author search accepting only a hit whose folded title equals or contains the folded cleaned title; two retries on `CatalogUnavailable`, then returns None).
- [ ] Failing tests with the fake catalog and an httpx `MockTransport` for `OpenLibraryCatalog.by_isbn` (`search.json?isbn=…`).
- [ ] Implement, suite, commit.

### Task 4: Running an import
**Files:** Modify `bookd/importer.py`; Test `tests/test_import_run.py`.
**Interfaces:** Produces `create_job(db, user, rows) -> ImportJob` (400-style `ImportFileError` if the reader has an active one), `run_job(session_factory, job_id, catalog, pause=0.3)`, `launch(job_id)` (starts a daemon thread with the real engine and catalog), `resume_unfinished(session_factory, catalog)`.
- [ ] Failing tests: mapping of state/stars/dates/review; matched book saved via `save_book`; unmatched becomes `GR<id>` book with `pending_link`; existing entry untouched and counted; second identical import changes nothing; catalog down sends rows to the inbox; progress counters; `imported=True` on every created entry; resume continues from `processed`; row without a usable shelf is skipped.
- [ ] Implement, suite, commit.

### Task 5: Inbox logic
**Files:** Modify `bookd/importer.py` (or `bookd/inbox.py`); Test `tests/test_import_inbox.py`.
**Interfaces:** Produces `pending_entries(db, user) -> list[ShelfEntry]`, `link_entry(db, user, entry, hit) -> bool` (False when the reader already owned the target and the placeholder entry was dropped), `keep_entry(db, entry)`, and orphan placeholder cleanup.
- [ ] Failing tests: link moves state/stars/review/dates and clears the flag; existing target wins; placeholder book deleted when unreferenced and kept when another reader uses it; keep clears the flag; remove deletes the entry.
- [ ] Implement, suite, commit.

### Task 6: Pages
**Files:** Create `bookd/routes/imports.py`, `bookd/templates/import_form.html`, `import_status.html`, `_import_progress.html`, `import_inbox.html`, `_inbox_item.html`; Modify `bookd/main.py`, `profile.html`, `bookd/routes/profile.py`, `style.css`; Test `tests/test_import_pages.py`.
**Interfaces:** Routes: `GET/POST /importar`, `GET /importar/{id}` (full page; with `HX-Request` returns the progress fragment, which stops polling when done), `GET /importar/pendientes`, `GET /importar/pendientes/{entry_id}/buscar?q=`, `POST /importar/pendientes/{entry_id}/vincular` (form `ol_id`), `/mantener`, `/quitar`. `launch` is a dependency so tests replace it. Profile (own) shows "Importar desde Goodreads" and a notice with the pending count when above zero.
- [ ] Failing tests: form page; upload valid CSV creates a job and redirects; bad files give Spanish errors; status page and fragment show counts; another reader's job/entry is 404; inbox lists pending items; link/keep/remove work; profile notice appears only with pending items; signed-out redirects.
- [ ] Implement per the design; resume unfinished jobs at startup when `APP_ENV != test`; suite, commit.

### Task 7: End to end
**Files:** Modify `e2e/tests/flows.spec.ts`.
- [ ] Spec: upload a small CSV (one matching "Rayuela", one unknown), wait for the summary, see the book on the profile shelf, open the inbox, link the unknown one to "Pedro Páramo", confirm the inbox is empty and a follower's Inicio shows nothing new.
- [ ] Screenshots in light and dark of form, progress, summary and inbox; fix visible defects. Full suite, push, open PR (no merge).
