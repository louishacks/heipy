# Deploying Heipy on Infomaniak

This guide puts Heipy online in Switzerland: production on one Infomaniak Public Cloud
instance, staging on a VPS Lite, Apertus through Infomaniak AI Services, encrypted backups in
Infomaniak Object Storage. Every file it uses is in [`deploy/`](../deploy) and the
`Dockerfile`. The security reasoning is in [deployment-security.md](deployment-security.md)
and [encryption.md](encryption.md).

Heipy is an independent project, not affiliated with Infomaniak.

## What runs where

```
Internet ──HTTPS──> Caddy ──> Heipy API (2 workers) ──unix socket──> Redis (memory only)
                     │              │
                     │              ├──> Infomaniak AI Services (Apertus)
                     │              └──> BFS / SNB public APIs (series ids only)
                     └── Let's Encrypt certificates (renewed automatically)
```

| Piece | Where | Notes |
| --- | --- | --- |
| Production | Public Cloud instance `a2-ram4-disk20-perf1` (2 vCPU, 4 GB) | Created by OpenTofu (`deploy/tofu`), set up by `deploy/bootstrap.sh` through cloud-init |
| Staging | VPS Lite (1 vCPU, 2 GB) | Set up by running `deploy/bootstrap.sh` once by hand |
| Containers | `deploy/compose.yaml` | Caddy is the only service with open ports; Redis has no network at all; every container has a read-only root, no capabilities beyond what it needs, `no-new-privileges` |
| Releases | `.github/workflows/deploy.yml` | Builds the image once, ships it over SSH to staging, then to production (after your approval) |
| Updates | `unattended-upgrades` | Debian and Docker security updates every night, reboot at 03:30 when a kernel needs it |
| Backups | restic to Object Storage | Encrypted on the server before upload, nightly at about 02:15, 7 daily, 4 weekly, 6 monthly |

What is kept: nothing about the people who use Heipy. Traces are forced off in
`compose.yaml`, uvicorn and Caddy write no access log, uploads stay in memory and `/tmp` is a
tmpfs. Backups hold only the settings, the model usage ledger (tokens and cost, no content)
and the TLS certificates.

Monthly cost at Infomaniak's 2027 prices, excluding VAT and model usage: about CHF 9.40 for
the instance, CHF 3.35 for its public IPv4, CHF 2.70 for the VPS Lite, cents for backups.

## Steps

Allow about an hour the first time. Steps 1 to 4 happen in the Infomaniak Manager and on your
computer; the rest is copy and paste.

### 1. The domain: heipy.ch

| Name | Serves |
| --- | --- |
| `heipy.ch` | production |
| `www.heipy.ch` | a permanent redirect (301) to `heipy.ch`, path and query kept |
| `staging.heipy.ch` | staging, sent with `X-Robots-Tag: noindex, nofollow` so search engines skip it |

The domain is registered at Infomaniak, so its DNS zone is edited in the Manager (step 6).
Caddy obtains and renews a Let's Encrypt certificate for each name once the name resolves to
the server. Before going live, turn on DNSSEC for `heipy.ch` in the Manager and lower the
records' TTL to 300 seconds, so a change of address spreads within minutes.

### 2. Create the Public Cloud project

1. In the Infomaniak Manager, open Public Cloud and create a project (choose its
   password and keep it in your password manager).
2. Sign Infomaniak's data processing agreement (DPA) for the account. Under the nFADP,
   Infomaniak processes data on your behalf, and the DPA records it.
3. Download the OpenRC file of the project (Manager or Horizon dashboard). It names the
   region (`OS_REGION_NAME`, for example `dc3-a`).

### 3. Create the keys

On your computer:

```sh
ssh-keygen -t ed25519 -f ~/.ssh/heipy-deploy -C heipy-deploy -N ""   # for GitHub Actions
ssh-keygen -t ed25519 -f ~/.ssh/heipy-admin -C heipy-admin           # for you, with a passphrase
```

The deploy key lets GitHub Actions log in as `deploy`, a user in the Docker group with no
sudo. Docker access is equivalent to root on that machine, so treat the private half as a
production secret: it only ever goes into GitHub's encrypted secrets.

Create an application credential limited to this project, so automation never uses your
password: in Horizon, Identity, Application Credentials, create one with the role `member`
and an expiry date (or `openstack application credential create --role member
--expires-at 2027-12-31T23:59:59 heipy-tofu` with the OpenStack client). Save its id and
secret in your password manager: the secret is shown once.

In the Manager, create Object Storage (S3) credentials too. OpenTofu keeps its state in a
bucket there, and the servers' backups go to another one (step 9).

### 4. Create the production instance with OpenTofu

The workflow **Infra apply** (`.github/workflows/infra-apply.yml`) runs OpenTofu on a GitHub
runner, so nothing needs installing on your computer. Its state is stored in your Object
Storage, encrypted by OpenTofu (AES-GCM, key derived from `TOFU_STATE_PASSPHRASE`) before it
leaves the runner; the saved plan is encrypted the same way.

1. In the repository settings, Environments, create `infra` and add yourself as a required
   reviewer. Add to it:

   | Kind | Name | Value |
   | --- | --- | --- |
   | Secret | `OS_APPLICATION_CREDENTIAL_ID` | the application credential's id |
   | Secret | `OS_APPLICATION_CREDENTIAL_SECRET` | its secret |
   | Secret | `S3_ACCESS_KEY`, `S3_SECRET_KEY` | the Object Storage keys |
   | Secret | `TOFU_STATE_PASSPHRASE` | a random passphrase of 16+ characters without `"`, `\` or `$`; keep a copy in your password manager, the state cannot be read without it |
   | Variable | `OS_REGION_NAME` | the region of the OpenRC file, e.g. `dc3-a` |
   | Variable | `S3_ENDPOINT` | the Object Storage address, e.g. `https://s3.gva2.infomaniak.cloud` |
   | Variable | `TOFU_STATE_BUCKET` | e.g. `heipy-tofu-state` (created on the first run if missing) |
   | Variable | `DEPLOY_SSH_PUBLIC_KEY` | the content of `heipy-deploy.pub` |
   | Variable | `ADMIN_SSH_PUBLIC_KEY` | the content of `heipy-admin.pub` |
   | Variable | `TOFU_IMAGE` | optional: the Debian image name, if `Debian 13 trixie` is not offered |

2. Actions, Infra apply, Run workflow, with "Apply" left off. Approve the run: the job
   summary shows the plan (a key pair, a security group with 80 and 443 open, 22 for SSH and
   ICMP, and the instance).
3. Run it again with "Apply" ticked. Approve the plan job, read the plan, then approve the
   apply job. The summary ends with the instance's IPv4 and IPv6 for the DNS (step 6).

To run OpenTofu from your own computer instead, export the same values (`OS_*`,
`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_ENDPOINT_URL_S3`), load the encryption
settings with `export TF_ENCRYPTION="$(bash ../tofu-encryption.sh | sed '1d;$d')"`, then
`tofu init -backend-config=bucket=heipy-tofu-state`, `tofu plan` and `tofu apply` in
`deploy/tofu`, with the two public keys in `terraform.tfvars`.

Cloud-init then runs `bootstrap.sh` (a few minutes). Check it finished:

```sh
ssh -i ~/.ssh/heipy-admin debian@<ipv4> 'sudo cloud-init status --wait; docker --version'
```

### 5. Prepare the staging VPS Lite

1. Order a VPS Lite with Debian (the smallest is enough) and, in its firewall in the Manager,
   allow TCP 22, 80 and 443.
2. Copy and run the setup script with the public half of the deploy key:

```sh
scp deploy/bootstrap.sh <user>@<vps-ip>:
ssh <user>@<vps-ip> "sudo DEPLOY_SSH_PUBLIC_KEY='$(cat ~/.ssh/heipy-deploy.pub)' bash bootstrap.sh"
```

### 6. Point the DNS

In the Manager, open the DNS zone of `heipy.ch` and create these records (remove any
default `A` records that point to a parking page):

| Name | Type | Value | Why |
| --- | --- | --- | --- |
| `heipy.ch` | A, AAAA | the IPv4 and IPv6 shown at the end of Infra apply | production |
| `www.heipy.ch` | A, AAAA | the same addresses | redirect to `heipy.ch` |
| `staging.heipy.ch` | A, AAAA | the VPS Lite's addresses | staging |
| `heipy.ch` | CAA | `0 issue "letsencrypt.org"` | only Let's Encrypt may issue certificates for the domain |
| `heipy.ch` | MX | `0 .` | the domain receives no mail ("null MX") |
| `heipy.ch` | TXT | `v=spf1 -all` | no server may send mail as `@heipy.ch` |
| `_dmarc.heipy.ch` | TXT | `v=DMARC1; p=reject;` | receivers reject mail that pretends to come from the domain |

The last three stop spoofed mail while the domain has no mailbox. When a mailbox is added
(Infomaniak Mail or kSuite), replace them with the MX, SPF and DMARC records Infomaniak gives.

Wait until `dig +short heipy.ch`, `dig +short www.heipy.ch` and `dig +short staging.heipy.ch`
answer with the right addresses before the first release.

### 7. Get the AI Services key

In the Manager, open AI Services, note the product id and create an API token. Fill a copy of
[`deploy/heipy.env.example`](../deploy/heipy.env.example): `MODEL_BASE_URL` with the
product id, `MODEL_API_KEY`, the operator and privacy contact, and a `MODEL_BUDGET` with the
prices per million tokens from Infomaniak's price page. Find the exact Apertus model id with
`uv run heipy probe` on your computer. Ask Infomaniak to confirm in writing that Apertus
requests are processed in Switzerland, as the AI Services page states, before you write it in
the privacy notice.

### 8. Configure GitHub

In the repository settings:

1. Environments: create `staging` and `production`. On `production`, add yourself as a
   required reviewer, so every release to production waits for your approval.
2. In each environment, add:

   | Kind | Name | Value |
   | --- | --- | --- |
   | Variable | `DEPLOY_HOST` | the server's IPv4 |
   | Variable | `HEIPY_DOMAIN` | `heipy.ch` (production) or `staging.heipy.ch` (staging) |
   | Variable | `HEIPY_REDIRECT_HOSTS` | production only: `www.heipy.ch` |
   | Variable | `ACME_EMAIL` | an address you read, for Let's Encrypt's certificate notices (not `@heipy.ch` while it has no mailbox) |
   | Secret | `DEPLOY_SSH_KEY` | the content of `~/.ssh/heipy-deploy` (private half) |
   | Secret | `DEPLOY_KNOWN_HOSTS` | the output of `ssh-keyscan -t ed25519 <ip>`, after checking the fingerprint against the server's console |
   | Secret | `HEIPY_ENV` | the filled `heipy.env` (staging may use a smaller `MODEL_BUDGET`) |

3. Repository variables (Secrets and variables, Actions, Variables): `DEPLOY_STAGING=true`,
   then `DEPLOY_PRODUCTION=true` once staging works.

From then on, every merge to `main` builds the image, releases it to staging, checks
`https://staging.heipy.ch/health` from outside, and waits for your approval before production.
A release can also be started by hand from the Actions tab (Deploy, Run workflow).

### 9. Turn on the backups

1. In the Manager, create Object Storage credentials (the S3-compatible Ceph platform) and a
   bucket, for example `heipy-backups`.
2. On each server, create `/etc/heipy/backup.env` (mode 600, root):

```sh
sudo install -m 600 /dev/null /etc/heipy/backup.env
sudoedit /etc/heipy/backup.env
```

```sh
RESTIC_REPOSITORY=s3:https://s3.gva2.infomaniak.cloud/heipy-backups/prod
RESTIC_PASSWORD=<long random password, also in your password manager>
AWS_ACCESS_KEY_ID=<access key>
AWS_SECRET_ACCESS_KEY=<secret key>
```

3. Run it once: `sudo systemctl start heipy-backup && sudo journalctl -u heipy-backup`.

Without `RESTIC_PASSWORD` the backups cannot be read by anyone, including you: keep it
outside the server. Check the endpoint name in the Manager; the address above is the one
Infomaniak's documentation gives for the Ceph platform.

## Operating

| Task | Command (on the server, in `/opt/heipy`) |
| --- | --- |
| State of the services | `docker compose ps` |
| Application logs (no request content) | `docker compose logs --tail 100 heipy` |
| Roll back to the previous release | `cp .env.previous .env && docker compose up -d --wait` |
| Restart everything | `docker compose up -d --force-recreate --wait` |
| List backups | `sudo bash -c 'set -a; . /etc/heipy/backup.env; restic snapshots'` |
| Restore a backup | `sudo bash -c 'set -a; . /etc/heipy/backup.env; restic restore latest --target /root/restore'` |

To give production more power, change `flavor` in `terraform.tfvars` (for example
`a4-ram8-disk20-perf1`) and run `tofu apply`; the resize restarts the instance (a few
minutes). Keep instances at 8 GB of RAM or less: from 2027, larger Infomaniak flavors cost
about three times more, so two small instances behind a load balancer are cheaper than one
large one.

## Choices and limits

- SSH is open to every address because GitHub-hosted runners have no fixed address. Only key
  logins are accepted and fail2ban bans repeated failures. To close it, set
  `ssh_allowed_cidrs` to your own address and deploy from a self-hosted runner.
- Infomaniak's network protects against DDoS. No managed web application firewall is in its
  price list; Heipy's own rate limits, body size limit and `MODEL_BUDGET` fill that role.
- No CDN or proxy outside Switzerland sits in front of the site, because it would decrypt
  the traffic abroad.
- One instance means a restart is a short outage (updates, resizes). The next step, when
  availability matters, is a load balancer and two instances, with Redis moved to a small
  instance on the private network over `rediss://`.
