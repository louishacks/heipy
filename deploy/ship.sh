#!/usr/bin/env bash
# Run by the deploy workflow on the GitHub runner: copies the image and the stack files to
# the server over SSH, writes peritus.env from the PERITUS_ENV secret, runs release.sh,
# then checks https://$PERITUS_DOMAIN/health from outside.
set -euo pipefail

: "${DEPLOY_HOST:?}" "${PERITUS_DOMAIN:?}" "${ACME_EMAIL:?}" "${TAG:?}"
: "${DEPLOY_SSH_KEY:?}" "${DEPLOY_KNOWN_HOSTS:?}"
remote="deploy@${DEPLOY_HOST}"

umask 077
mkdir -p ~/.ssh
printf '%s\n' "$DEPLOY_SSH_KEY" > ~/.ssh/deploy_key
printf '%s\n' "$DEPLOY_KNOWN_HOSTS" > ~/.ssh/known_hosts
ssh_opts=(-i ~/.ssh/deploy_key -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes)

dir=$(dirname "$0")
scp "${ssh_opts[@]}" peritus-image.tar.gz "$dir/compose.yaml" "$dir/Caddyfile" \
  "$dir/release.sh" "$remote:/opt/peritus/"
if [ -n "${PERITUS_ENV:-}" ]; then
  printf '%s\n' "$PERITUS_ENV" | ssh "${ssh_opts[@]}" "$remote" \
    'umask 077 && cat > /opt/peritus/peritus.env'
fi
# Expanded here on purpose, quoted with %q for the remote shell.
remote_cmd=$(printf 'PERITUS_DOMAIN=%q ACME_EMAIL=%q bash /opt/peritus/release.sh /opt/peritus/peritus-image.tar.gz %q' \
  "$PERITUS_DOMAIN" "$ACME_EMAIL" "$TAG")
# shellcheck disable=SC2029
ssh "${ssh_opts[@]}" "$remote" "$remote_cmd"

for _ in $(seq 1 30); do
  if curl -fsS --max-time 5 "https://${PERITUS_DOMAIN}/health"; then
    echo
    echo "ship: https://${PERITUS_DOMAIN} answers"
    exit 0
  fi
  sleep 5
done
echo "ship: https://${PERITUS_DOMAIN}/health did not answer" >&2
exit 1
