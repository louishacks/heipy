#!/usr/bin/env bash
# Run on the server by the deploy workflow, from /opt/peritus:
#   PERITUS_DOMAIN=... ACME_EMAIL=... bash release.sh peritus-image.tar.gz <tag>
# Loads the image, records the previous release for rollback, restarts the stack and
# waits until every service is healthy. Keeps the current and the previous image only.
set -euo pipefail
cd "$(dirname "$0")"

archive=${1:?image archive}
tag=${2:?image tag}
: "${PERITUS_DOMAIN:?}"
: "${ACME_EMAIL:?}"

if [ ! -s peritus.env ]; then
  echo "release: /opt/peritus/peritus.env is missing (set the PERITUS_ENV secret)" >&2
  exit 1
fi

docker load --quiet --input "$archive"
rm -f "$archive"

if [ -f .env ]; then cp .env .env.previous; fi
umask 077
cat > .env <<ENV
PERITUS_DOMAIN=${PERITUS_DOMAIN}
ACME_EMAIL=${ACME_EMAIL}
PERITUS_IMAGE=peritus:${tag}
ENV

docker compose up --detach --wait --wait-timeout 180 --remove-orphans

previous=""
if [ -f .env.previous ]; then
  previous=$(sed -n 's/^PERITUS_IMAGE=//p' .env.previous)
fi
docker image ls peritus --format '{{.Repository}}:{{.Tag}}' | while read -r image; do
  if [ "$image" != "peritus:${tag}" ] && [ "$image" != "$previous" ]; then
    docker image rm "$image" >/dev/null || true
  fi
done
docker image prune --force >/dev/null
echo "release: peritus:${tag} is live (previous: ${previous:-none})"
