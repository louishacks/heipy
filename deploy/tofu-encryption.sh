#!/usr/bin/env bash
# Print TF_ENCRYPTION for $GITHUB_ENV: OpenTofu encrypts state and plan files (AES-GCM,
# key derived from TOFU_STATE_PASSPHRASE) before they leave the runner.
set -euo pipefail
: "${TOFU_STATE_PASSPHRASE:?set the TOFU_STATE_PASSPHRASE secret (16+ characters)}"
if [ "${#TOFU_STATE_PASSPHRASE}" -lt 16 ]; then
  echo "TOFU_STATE_PASSPHRASE must have 16 characters or more" >&2
  exit 1
fi
# shellcheck disable=SC1003
case "$TOFU_STATE_PASSPHRASE" in
  *'"'* | *'\'* | *'$'*)
    echo 'TOFU_STATE_PASSPHRASE must not contain ", \ or $' >&2
    exit 1
    ;;
esac
delimiter="EOF_$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
echo "TF_ENCRYPTION<<${delimiter}"
cat <<HCL
key_provider "pbkdf2" "main" {
  passphrase = "${TOFU_STATE_PASSPHRASE}"
}
method "aes_gcm" "main" {
  keys = key_provider.pbkdf2.main
}
state {
  method   = method.aes_gcm.main
  enforced = true
}
plan {
  method   = method.aes_gcm.main
  enforced = true
}
HCL
echo "${delimiter}"
