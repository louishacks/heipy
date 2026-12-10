#!/usr/bin/env bash
# Run by the deploy workflow on the GitHub runner: copies the image and the stack files to
# the server over SSH, writes heipy.env from the HEIPY_ENV secret, runs release.sh,
# then checks https://$HEIPY_DOMAIN/health from outside.
set -euo pipefail

: "${DEPLOY_HOST:?}" "${HEIPY_DOMAIN:?}" "${ACME_EMAIL:?}" "${TAG:?}"
: "${DEPLOY_SSH_KEY:?}" "${DEPLOY_KNOWN_HOSTS:?}"
remote="deploy@${DEPLOY_HOST}"

umask 077
mkdir -p ~/.ssh
# Values pasted from Windows may carry CRLF line ends, which ssh rejects: drop the CRs.
printf '%s\n' "$DEPLOY_SSH_KEY" | tr -d '\r' > ~/.ssh/deploy_key
printf '%s\n' "$DEPLOY_KNOWN_HOSTS" | tr -d '\r' > ~/.ssh/known_hosts
# Host names and fingerprints are public: print them so a wrong DEPLOY_KNOWN_HOSTS is visible.
if ! ssh-keygen -lf ~/.ssh/known_hosts; then
  echo "DEPLOY_KNOWN_HOSTS holds no valid key line: paste the line from 'ssh-keyscan -t ed25519 $DEPLOY_HOST' that starts with the address." >&2
  exit 1
fi
ssh_opts=(-i ~/.ssh/deploy_key -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes)

dir=$(dirname "$0")
scp "${ssh_opts[@]}" heipy-image.tar.gz "$dir/compose.yaml" "$dir/Caddyfile" \
  "$dir/release.sh" "$remote:/opt/heipy/"
if [ -n "${HEIPY_ENV:-}" ]; then
  printf '%s\n' "$HEIPY_ENV" | tr -d '\r' | ssh "${ssh_opts[@]}" "$remote" \
    'umask 077 && cat > /opt/heipy/heipy.env'
fi
# Expanded here on purpose, quoted with %q for the remote shell.
remote_cmd=$(printf 'HEIPY_DOMAIN=%q HEIPY_REDIRECT_HOSTS=%q ACME_EMAIL=%q bash /opt/heipy/release.sh /opt/heipy/heipy-image.tar.gz %q' \
  "$HEIPY_DOMAIN" "${HEIPY_REDIRECT_HOSTS:-}" "$ACME_EMAIL" "$TAG")
# shellcheck disable=SC2029
ssh "${ssh_opts[@]}" "$remote" "$remote_cmd"

for _ in $(seq 1 30); do
  if curl -fsS --max-time 5 "https://${HEIPY_DOMAIN}/health"; then
    echo
    echo "ship: https://${HEIPY_DOMAIN} answers"
    exit 0
  fi
  sleep 5
done
echo "ship: https://${HEIPY_DOMAIN}/health did not answer" >&2
exit 1
