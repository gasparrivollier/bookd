# Bookd — design

Status: draft, waiting for approval. Date: 2026-12-29.

## Intent

A web app like Letterboxd, but for books. Each person keeps a simple log of what they want to read, are reading and have read, with a rating and a review. People can follow each other and see a small feed of news. A reading club picks one book at a time and its members review it at the end.

Why: the owner and their friends want a simple, pleasant place to track books and read together. **Simplicity and intuitiveness are the key quality of the product.** When in doubt, leave a feature out.

## Goals

- Track books in three states: want to read, reading, read. Read books get a half-star rating (0.5 to 5) and an optional review.
- Sign in with a Google account only. No passwords.
- Follow other users, no approval needed. A feed shows only two kinds of news from people you follow: "X finished a book" and "X added a book to want to read".
- Reading clubs: one admin (the creator) sets the book the club is reading now. Members write their review when they finish. The admin moves the club to the next book. The club keeps a history of past books.
- Mobile-first, runs on the owner's VPS, UI in Spanish (Argentine voseo: "Ingresá", "Probá").

## Non-goals (first version)

Comments, likes, lists, messages, votes for the next book, schedules, chapter or page progress, reading goals, dark mode, English UI, native apps, private profiles, importing from Goodreads, admin transfer, deleting a club's history.

## Anti-goals

Anything that makes the app feel heavy: more than one primary action per screen, settings pages, onboarding tours, notifications, a noisy feed.

## Constraints

- Hosted on the existing VPS, behind the shared `edge` Caddy (separate repo `gasparrivollier/edge`), same deploy pattern as Yvoty: images on `ghcr.io`, `deploy/deploy.sh <sha>`, Podman/Docker compose.
- Google sign-in needs an OAuth client and a real domain. The domain must still be bought (owner's task). Development works on `localhost`, which Google allows.
- The repo is public: no secrets, keys or personal data in it.
- Free GitHub plan: keep CI cheap (CI on pull requests and main only, cancel superseded runs, artifact retention at most 14 days, no BuildKit record uploads). See the cleanup done in BDG-Tracker, PopiWatch and yvoty.

## Approaches considered

1. **Server-rendered web (FastAPI, Postgres, Jinja2 templates with HTMX). Chosen.** Fast on phones, shareable links (`/u/<name>`, `/libro/<id>`), one language, one container, reuses Yvoty's deploy. Trade-off: interactions are page and fragment based, not an app-like client.
2. Flutter web plus FastAPI API, as Yvoty. Reuses what the owner knows, but heavy first load and poor shareable links and previews.
3. React or Next.js plus an API. Most flexible UI, but a second language and a lot of tooling for an app that wants to stay simple.

## Decisions

Decided by the owner:
- Letterboxd-style book tracking, Google-only auth, clubs with one admin who sets the book, follow without approval, feed with only "finished" and "want to read", VPS hosting, bottom navigation bar with four tabs: **Inicio, Buscar, Club, Perfil**.
- UI draft approved (see below).

My calls (the owner can change them):
- **Stack:** Python 3.13, FastAPI, SQLAlchemy 2 with Alembic, Postgres, Jinja2 + HTMX, `uv`, Authlib for Google OpenID Connect, signed session cookie, pytest. Styling is plain CSS, no framework.
- **Book catalog:** Open Library (free, no key, has Spanish editions). A book is copied into our database the first time someone adds it, so pages never depend on Open Library being up.
- **Profiles and diaries are public**, because following needs no approval. Reviews are public.
- **Clubs:** a user can belong to several. Joining is through an invite link the admin shares. The admin is the creator and cannot be changed in v1. The Club tab shows the list if the user has more than one club.
- **Club review = normal review** of that book, tagged with the club. It also appears in the member's diary, so nothing is written twice.
- **Feed events** are created when a book becomes "read" or "want to read". "Reading" produces no news. Removing a book removes its news. A book that goes from want to read to read produces a new "finished" item.
- **Rating** uses half stars. A review is optional and needs a rating only if the book is marked read.
- **Search** finds books (Open Library) and people (by display name).

## UI draft

Bottom bar on every screen: Inicio · Buscar · Club · Perfil.

- **Inicio:** a vertical list of news, each with cover, "Ana terminó *Cien años de soledad* ★★★★½" or "Leo quiere leer *Rayuela*", and the time. Empty state: a button to find people to follow.
- **Book page:** cover, title, author, one row of three buttons (Quiero leer, Leyendo, Leído) where one tap sets the state, then the rating and "Escribir reseña" (shown once it is marked read), then reviews from people you follow.
- **Club:** the book being read now with who chose it, how many reviews are in, "Escribir mi reseña", the history of past books, and "Cambiar libro" visible only to the admin.
- **Perfil:** name, how many people you follow, tabs Leyendo / Quiero leer / Leídos, a cover grid. Other people's profiles look the same with a Follow button.
- **Buscar:** one search field, results as a list of books and people.

Look: warm cream background, one warm accent color, large covers, light theme only.

## Data (outline)

users, books, shelf_entries (user, book, state, rating, review, club_id nullable, timestamps), follows, clubs, club_members, club_books (club, book, started_at, finished_at), feed items derived from shelf_entries (no separate table needed in v1).

## Testing

Backend unit and integration tests with pytest against Postgres. Google login is replaced by a fake in tests. A few Playwright end-to-end specs for the main flows (sign in, add a book, finish and rate, follow, see the feed, club review). Open Library is faked in tests.

## Left to the builder

Exact schema and URLs, colors and typography, how the Google fake works, session lifetime, pagination sizes, handling of books with no cover or no author, rate limiting of the Open Library calls, deployment files and domain wiring once the domain exists.
