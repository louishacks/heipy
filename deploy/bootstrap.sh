#!/usr/bin/env bash
# Prepare a fresh Debian server for Peritus. Idempotent: safe to run again.
# Used by cloud-init on the Public Cloud instance, and by hand on the staging VPS Lite:
#
#   sudo DEPLOY_SSH_PUBLIC_KEY="ssh-ed25519 AAAA... peritus-deploy" bash bootstrap.sh
#
# What it does: Docker from Docker's Debian repository, automatic security updates with a
# nightly reboot when needed, SSH by key only, fail2ban, a `deploy` user for GitHub
# Actions (Docker group, no sudo), /opt/peritus, and an encrypted nightly backup (restic)
# that starts working once /etc/peritus/backup.env exists.
set -euo pipefail

: "${DEPLOY_SSH_PUBLIC_KEY:?set DEPLOY_SSH_PUBLIC_KEY to the public half of the deploy key}"
export DEBIAN_FRONTEND=noninteractive

apt-get update -q
apt-get install -y -q ca-certificates curl gnupg unattended-upgrades apt-listchanges \
  fail2ban restic

# Docker Engine and the compose plugin from Docker's own repository.
install -m 0755 -d /etc/apt/keyrings
if [ ! -s /etc/apt/keyrings/docker.asc ]; then
  curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
fi
# shellcheck source=/dev/null
. /etc/os-release
echo "deb [signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian ${VERSION_CODENAME} stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update -q
apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-compose-plugin

install -d -m 0755 /etc/docker
cat > /etc/docker/daemon.json <<'JSON'
{
  "log-driver": "local",
  "log-opts": { "max-size": "10m", "max-file": "3" },
  "no-new-privileges": true,
  "live-restore": true
}
JSON
systemctl enable --now docker
systemctl restart docker

# Security updates every night (Debian and Docker), reboot at 03:30 if a kernel needs it.
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'APT'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
APT
cat > /etc/apt/apt.conf.d/51peritus-upgrades <<'APT'
Unattended-Upgrade::Origins-Pattern {
  "origin=Debian,codename=${distro_codename},label=Debian-Security";
  "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
  "origin=Debian,codename=${distro_codename}-updates";
  "origin=Docker,label=Docker CE";
};
Unattended-Upgrade::Remove-Unused-Dependencies "true";
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "03:30";
APT
systemctl enable --now unattended-upgrades

# SSH: keys only, no root login.
cat > /etc/ssh/sshd_config.d/50-peritus.conf <<'SSHD'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
X11Forwarding no
MaxAuthTries 3
SSHD
systemctl reload ssh || systemctl reload sshd

cat > /etc/fail2ban/jail.d/sshd.local <<'F2B'
[sshd]
enabled = true
backend = systemd
maxretry = 5
bantime = 1h
F2B
systemctl enable --now fail2ban
systemctl restart fail2ban

# The user GitHub Actions deploys with. The Docker group is root-equivalent on this
# machine: protect the private key as a production secret.
id deploy >/dev/null 2>&1 || useradd --create-home --shell /bin/bash deploy
usermod -aG docker deploy
install -d -m 0700 -o deploy -g deploy /home/deploy/.ssh
printf '%s\n' "$DEPLOY_SSH_PUBLIC_KEY" > /home/deploy/.ssh/authorized_keys
chown deploy:deploy /home/deploy/.ssh/authorized_keys
chmod 0600 /home/deploy/.ssh/authorized_keys
install -d -m 0750 -o deploy -g deploy /opt/peritus

# Nightly encrypted backup with restic (client-side encryption) to Object Storage.
# Backed up: settings in /opt/peritus and the state volumes (usage ledger, TLS certificates).
# Inactive until /etc/peritus/backup.env exists (see docs/deploy-infomaniak.md).
install -d -m 0700 /etc/peritus
cat > /usr/local/sbin/peritus-backup <<'SH'
#!/usr/bin/env bash
set -euo pipefail
ENV_FILE=/etc/peritus/backup.env
if [ ! -r "$ENV_FILE" ]; then
  echo "peritus-backup: $ENV_FILE missing, nothing done"
  exit 0
fi
set -a; . "$ENV_FILE"; set +a
restic cat config >/dev/null 2>&1 || restic init
paths=(/opt/peritus)
for vol in peritus_peritus-state peritus_caddy-data; do
  dir=$(docker volume inspect -f '{{ .Mountpoint }}' "$vol" 2>/dev/null || true)
  if [ -n "$dir" ]; then paths+=("$dir"); fi
done
restic backup --host "$(hostname)" --tag peritus "${paths[@]}"
restic forget --host "$(hostname)" --tag peritus --prune \
  --keep-daily 7 --keep-weekly 4 --keep-monthly 6
SH
chmod 0750 /usr/local/sbin/peritus-backup

cat > /etc/systemd/system/peritus-backup.service <<'UNIT'
[Unit]
Description=Encrypted backup of Peritus settings and state (restic)
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/peritus-backup
UNIT
cat > /etc/systemd/system/peritus-backup.timer <<'UNIT'
[Unit]
Description=Nightly Peritus backup

[Timer]
OnCalendar=*-*-* 02:15
RandomizedDelaySec=20m
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now peritus-backup.timer

echo "bootstrap done: Docker $(docker --version | cut -d' ' -f3 | tr -d ,), deploy user ready, /opt/peritus created"
