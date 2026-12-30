#!/usr/bin/env bash
# Deploy one image tag (a git SHA) on the server.
# Run from the directory that holds compose.prod.yaml, bookd.caddy and .env, by the release workflow or by hand:
#   ./deploy.sh <tag>        # also the rollback command: pass the previous tag
# TLS and ports 80/443 belong to the shared edge Caddy (~/edge, repo "Edge"). After starting the
# containers this installs bookd.caddy there (retrying briefly: the edge may be mid-restart);
# EDGE_DIR overrides the location. A failure here fails the deploy.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

TAG="${1:-}"
[[ "$TAG" =~ ^[A-Za-z0-9_.-]+$ && "$TAG" != .* ]] || {
  echo "usage: ./deploy.sh <image-tag> (letters, digits, _ . - only)" >&2
  exit 2
}
[[ -f .env ]] || { echo ".env not found in $PWD" >&2; exit 2; }

env_value() { grep -E "^$1=" .env | tail -n1 | cut -d= -f2- || true; }

set_env() { # key value (value is a validated tag: no sed metacharacters)
  if grep -qE "^$1=" .env; then
    sed -i.bak -E "s|^$1=.*|$1=$2|" .env && rm -f .env.bak
  else
    printf '%s=%s\n' "$1" "$2" >> .env
  fi
}

compose() { docker compose --env-file .env -f compose.prod.yaml "$@"; }

DOMAIN="$(env_value DOMAIN)"
[[ -n "$DOMAIN" ]] || { echo "DOMAIN is not set in .env" >&2; exit 2; }
[[ "$DOMAIN" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] || { echo "DOMAIN in .env is not a plain hostname" >&2; exit 2; }
PREVIOUS="$(env_value TAG)"
EDGE_DIR="${EDGE_DIR:-$HOME/edge}"

install_edge_site() {
  [[ -f bookd.caddy ]] || { echo "bookd.caddy not found in $PWD" >&2; return 1; }
  [[ -x "$EDGE_DIR/install-site.sh" ]] || { echo "the edge is not installed at $EDGE_DIR" >&2; return 1; }
  local rendered rc=1
  rendered="$(mktemp)"
  sed "s|@DOMAIN@|${DOMAIN}|g" bookd.caddy > "$rendered"
  for _ in $(seq 1 "${EDGE_ATTEMPTS:-10}"); do
    if "$EDGE_DIR/install-site.sh" bookd "$rendered"; then rc=0; break; fi
    sleep "${EDGE_SLEEP:-3}"
  done
  rm -f "$rendered"
  return $rc
}

# Pull first, with the new tag only in this process: if it fails, .env and the running
# containers are untouched.
TAG="$TAG" compose pull
set_env TAG "$TAG"
echo "previous: ${PREVIOUS:-none}"
if ! compose up -d --remove-orphans; then
  echo "docker compose up failed for ${TAG}." >&2
  echo "roll back with: ./deploy.sh ${PREVIOUS:-<previous-tag>}" >&2
  exit 1
fi

if ! install_edge_site; then
  echo "could not install the Bookd site into the edge for ${TAG}." >&2
  echo "roll back with: ./deploy.sh ${PREVIOUS:-<previous-tag>}" >&2
  exit 1
fi

for _ in $(seq 1 "${HEALTH_ATTEMPTS:-30}"); do
  if curl -fsS --max-time 5 "https://${DOMAIN}/health" > /dev/null; then
    echo "deployed ${TAG} (previous: ${PREVIOUS:-none})"
    exit 0
  fi
  sleep "${HEALTH_SLEEP:-5}"
done

echo "health check failed for ${TAG}; the new containers are still running for inspection." >&2
echo "roll back with: ./deploy.sh ${PREVIOUS:-<previous-tag>}" >&2
exit 1
