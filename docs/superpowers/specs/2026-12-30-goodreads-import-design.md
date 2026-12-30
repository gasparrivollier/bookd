# Goodreads import — design

## Intent
A reader who already tracks books on Goodreads can bring their library into Litterato in one step, instead of re-entering hundreds of books. Goodreads has no public API; its own CSV export (*My Books → Import and export → Export Library*) is the only source.

## Decided by the owner
- The import runs **in the background** and loads while the reader keeps using the app.
- **Imported items never appear in anyone's feed** (no "terminó" / "agregó" for 300 books).
- Books Open Library cannot match go to an **inbox** ("Por vincular") where the reader searches the catalog and links the right book.

## Goals, non-goals
Goals: upload the CSV from Profile; see progress; get a summary; no data loss; no feed noise.
Non-goals (v1): automatic fuzzy matching beyond title+author; other sources, custom Goodreads shelves, multiple reads per book (Goodreads gives no dates for them), start dates, exporting from Litterato, overwriting what the reader already has.

## Behaviour
- **Where:** own Profile → "Importar desde Goodreads" → `/importar` (short instructions + file picker) → `/importar/{id}` progress page that polls every 2 s with HTMX and ends in a summary. Tab bar stays on Perfil.
- **Mapping:** `Exclusive Shelf` read / currently-reading / to-read → read / reading / want. `My Rating` 0–5 → `half_stars = rating × 2` (0 = unrated). `Date Read` → `read_at` (fallback `Date Added`); `Date Added` → `want_at`. `My Review` has HTML: strip tags, `<br>` to newline, trim to 5000 chars.
- **Matching, in order:** ISBN13, ISBN10 (Goodreads wraps them like `="978…"`), then title + author search with the series suffix removed. Accept a hit only if its title matches the cleaned title (accent-insensitive, `fold`). ~0.3 s pause between Open Library calls.
- **Unmatched go to the inbox.** They are saved right away as a local book (id `GR<goodreads id>`, title/author/year from the CSV, no cover) with the reader's shelf entry flagged `pending_link`, so nothing is lost and counts stay right. They behave like any book until linked.
- **Inbox "Por vincular"** (`/importar/pendientes`, linked from the summary and from a notice on the own Profile while any are pending). Each item shows the Goodreads title and author and a search box prefilled with them (HTMX, same Open Library search as Buscar). Actions per item: **Vincular** a result, **Dejar así** (keep without cover, leaves the inbox) or **Quitar** (removes the entry).
- **Linking** moves the reader's shelf entry (state, rating, review, dates) from the local book to the chosen catalog book and clears the flag. If the reader already has an entry for that catalog book, the existing one wins and the placeholder entry is dropped (the inbox tells them). The local placeholder book is deleted once nobody references it.
- **Existing shelf entries are left untouched** and counted as "ya estaban".
- **Feed:** `ShelfEntry.imported` (bool, default false). The feed ignores imported entries. Any later change of state by the reader on that entry clears the flag (it is then a real event); editing the review does not.
- **Limits:** file ≤ 5 MB, ≤ 5000 rows, required columns `Title` and `Exclusive Shelf`, otherwise a friendly Spanish error. One active import per reader.
- **Summary:** counts per shelf, matched / sent to the inbox / already there, with a link to the inbox.

## Constraints and risks
- Open Library can be slow or down: transient errors retry twice, then the row goes to the inbox (never loses the book), where linking works again once the catalog is back.
- Server restarts: unfinished imports resume at startup (rows already processed are skipped).
- Privacy: only ISBNs and titles go to Open Library, same as search. The uploaded CSV is deleted when the import ends.

## Approaches
1. **In-process background thread, progress in the database (chosen).** Fits the single container; survives restarts by resuming.
2. Synchronous request: simple, but minutes-long requests time out behind the proxy.
3. Job queue with Redis: robust, but a new service for one feature.

## Left to the builder
Exact CSV parsing details, wording of the Spanish messages, progress bar styling (reuse the app's tokens).
