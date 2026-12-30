# Goodreads import — design

## Intent
A reader who already tracks books on Goodreads can bring their library into Litterato in one step, instead of re-entering hundreds of books. Goodreads has no public API; its own CSV export (*My Books → Import and export → Export Library*) is the only source.

## Decided by the owner
- The import runs **in the background** and loads while the reader keeps using the app.
- **Imported items never appear in anyone's feed** (no "terminó" / "agregó" for 300 books).
- Unmatched books are **kept** (owner accepted my recommendation).

## Goals, non-goals
Goals: upload the CSV from Profile; see progress; get a summary; no data loss; no feed noise.
Non-goals (v1): other sources, custom Goodreads shelves, multiple reads per book (Goodreads gives no dates for them), start dates, exporting from Litterato, overwriting what the reader already has.

## Behaviour
- **Where:** own Profile → "Importar desde Goodreads" → `/importar` (short instructions + file picker) → `/importar/{id}` progress page that polls every 2 s with HTMX and ends in a summary. Tab bar stays on Perfil.
- **Mapping:** `Exclusive Shelf` read / currently-reading / to-read → read / reading / want. `My Rating` 0–5 → `half_stars = rating × 2` (0 = unrated). `Date Read` → `read_at` (fallback `Date Added`); `Date Added` → `want_at`. `My Review` has HTML: strip tags, `<br>` to newline, trim to 5000 chars.
- **Matching, in order:** ISBN13, ISBN10 (Goodreads wraps them like `="978…"`), then title + author search with the series suffix removed. Accept a hit only if its title matches the cleaned title (accent-insensitive, `fold`). ~0.3 s pause between Open Library calls.
- **Unmatched:** saved as a local book with id `GR<goodreads id>`, title/author/year from the CSV, no cover. It behaves like any book (book page, shelves, profile).
- **Existing shelf entries are left untouched** and counted as "ya estaban".
- **Feed:** `ShelfEntry.imported` (bool, default false). The feed ignores imported entries. Any later change of state by the reader on that entry clears the flag (it is then a real event); editing the review does not.
- **Limits:** file ≤ 5 MB, ≤ 5000 rows, required columns `Title` and `Exclusive Shelf`, otherwise a friendly Spanish error. One active import per reader.
- **Summary:** counts per shelf, matched / without cover / already there, and the list of books not found in Open Library.

## Constraints and risks
- Open Library can be slow or down: transient errors retry twice, then the row is kept as unmatched (never loses the book).
- Server restarts: unfinished imports resume at startup (rows already processed are skipped).
- Privacy: only ISBNs and titles go to Open Library, same as search. The uploaded CSV is deleted when the import ends.

## Approaches
1. **In-process background thread, progress in the database (chosen).** Fits the single container; survives restarts by resuming.
2. Synchronous request: simple, but minutes-long requests time out behind the proxy.
3. Job queue with Redis: robust, but a new service for one feature.

## Left to the builder
Exact CSV parsing details, wording of the Spanish messages, progress bar styling (reuse the app's tokens).
