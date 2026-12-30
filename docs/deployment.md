# Deploying Litterato (litterato.com)

Litterato (repo and image name: `bookd`) runs on the same VPS as Yvoty, behind the shared **edge** Caddy (repo `gasparrivollier/edge`, `~/edge` on the VPS), which owns ports 80/443 and the TLS certificates. A release is a `v*` tag: CI runs, the image is built and pushed to `ghcr.io`, and `deploy/deploy.sh <sha>` starts it.

## One-time setup

1. **Buy a domain** and point its A (and AAAA) records, plus `www`, at the VPS.
2. **Google sign-in.** In Google Cloud Console create a project, configure the OAuth consent screen, and create an OAuth client of type *Web application* with the authorized redirect URI `https://<domain>/auth/callback`. Keep the client id and secret. (For local development add `http://localhost:8000/auth/callback`.)
3. **VPS directory.** As the deploy user: `mkdir ~/bookd`, then create `~/bookd/.env` (mode 600) with:
   ```
   DOMAIN=<domain>
   IMAGE_REPO=ghcr.io/gasparrivollier/bookd
   POSTGRES_PASSWORD=<random>
   SESSION_SECRET=<random, 32+ characters>   # e.g. openssl rand -hex 32
   GOOGLE_CLIENT_ID=<from step 2>
   GOOGLE_CLIENT_SECRET=<from step 2>
   GOOGLE_BOOKS_API_KEY=<optional: Google Books API key; without it only Open Library is searched>
   ```
   `deploy.sh` writes `TAG` into this file; do not set it by hand.
4. **Registry access.** The image is public if the repository is public and the package is linked to it (the Dockerfile sets the `source` label). Otherwise run `docker login ghcr.io` on the VPS once with a token that has `read:packages`.
5. **GitHub.** In the repository settings create an environment named `production` and the secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS` (same values as Yvoty's, with the user's `~/bookd` directory).
6. The external network `edge` already exists from Yvoty (`docker network create edge` otherwise).

The app refuses to start with `APP_ENV=production` if `SESSION_SECRET` is the development default or shorter than 32 characters, if the Google credentials are empty, or if `BASE_URL` is not a public https URL.

## Releasing

```bash
git tag v0.1.0 && git push origin v0.1.0
```

The Release workflow runs CI, builds `ghcr.io/gasparrivollier/bookd/bookd:<sha>`, copies `compose.prod.yaml`, `deploy.sh` and `bookd.caddy` to `~/bookd`, and runs `./deploy.sh <sha>`. The container applies database migrations on start. The deploy succeeds when `https://<domain>/health` answers.

## Rollback

Actions → Release → *Run workflow* with `rollback_sha` set to the full commit SHA to restore, or on the VPS: `cd ~/bookd && ./deploy.sh <previous-sha>` (the previous tag is printed by every deploy). Migrations are not reverted automatically; only roll back across a migration after checking it is backward compatible.

## Costs on the free GitHub plan

CI runs on pull requests and `main` only and cancels superseded runs; the end-to-end job runs on pull requests only; no artifacts are uploaded and BuildKit records are disabled. Keep it that way.
