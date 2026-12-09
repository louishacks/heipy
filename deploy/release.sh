#!/usr/bin/env bash
# Run on the server by the deploy workflow, from /opt/heipy:
#   HEIPY_DOMAIN=... [HEIPY_REDIRECT_HOSTS=...] ACME_EMAIL=... bash release.sh heipy-image.tar.gz <tag>
# Loads the image, records the previous release for rollback, restarts the stack and
# waits until every service is healthy. Keeps the current and the previous image only.
set -euo pipefail
cd "$(dirname "$0")"

archive=${1:?image archive}
tag=${2:?image tag}
: "${HEIPY_DOMAIN:?}"
: "${ACME_EMAIL:?}"

if [ ! -s heipy.env ]; then
  echo "release: /opt/heipy/heipy.env is missing (set the HEIPY_ENV secret)" >&2
  exit 1
fi

docker load --quiet --input "$archive"
rm -f "$archive"

if [ -f .env ]; then cp .env .env.previous; fi
umask 077
cat > .env <<ENV
HEIPY_DOMAIN=${HEIPY_DOMAIN}
HEIPY_REDIRECT_HOSTS=${HEIPY_REDIRECT_HOSTS:-}
ACME_EMAIL=${ACME_EMAIL}
HEIPY_IMAGE=heipy:${tag}
ENV

docker compose up --detach --wait --wait-timeout 180 --remove-orphans

previous=""
if [ -f .env.previous ]; then
  previous=$(sed -n 's/^HEIPY_IMAGE=//p' .env.previous)
fi
docker image ls heipy --format '{{.Repository}}:{{.Tag}}' | while read -r image; do
  if [ "$image" != "heipy:${tag}" ] && [ "$image" != "$previous" ]; then
    docker image rm "$image" >/dev/null || true
  fi
done
docker image prune --force >/dev/null
echo "release: heipy:${tag} is live (previous: ${previous:-none})"
