#!/usr/bin/env bash
# Company Control Chiajna – install on a fresh Ubuntu Server LTS (24.04+).
# Used for the cloud TEST server now and, later, for the company's own server.
#
#   sudo bash install-server.sh --domain control-test.example.ro [--env staging] [--demo] [--branch main]
#
# Without a DNS name yet, a test server can use <ip-with-dashes>.sslip.io as --domain.
# --branch is for the TEST server only (e.g. an open feature branch); production always uses main.
#
# - installs Docker, firewall, automatic security updates, fail2ban
# - clones the public repository to /opt/ccc and generates /opt/ccc/infra/compose/.env
#   with random secrets (the .env never leaves the server and is never committed)
# - starts the stack, creates the first administrator and prints its temporary password once
# - installs a systemd timer that deploys new commits from `main` only after CI passed
set -euo pipefail

REPO_URL="https://github.com/Adriancu91/company-control-chiajna.git"
APP_DIR="/opt/ccc"
DOMAIN=""
ENV_NAME="staging"
DEMO=0
BRANCH="main"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain) DOMAIN="$2"; shift 2 ;;
    --env) ENV_NAME="$2"; shift 2 ;;
    --demo) DEMO=1; shift ;;
    --branch) BRANCH="$2"; shift 2 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
done
[[ $EUID -eq 0 ]] || { echo "run as root (sudo)"; exit 1; }
[[ -n "$DOMAIN" ]] || { echo "--domain is required (DNS A record must point to this server)"; exit 1; }
[[ "$ENV_NAME" == "staging" || "$ENV_NAME" == "production" ]] || { echo "--env staging|production"; exit 1; }
if [[ "$ENV_NAME" == "production" && $DEMO -eq 1 ]]; then echo "--demo is not allowed in production"; exit 1; fi
if [[ "$ENV_NAME" == "production" && "$BRANCH" != "main" ]]; then echo "production deploys main only"; exit 1; fi
[[ "$BRANCH" =~ ^[A-Za-z0-9._/-]+$ ]] || { echo "invalid --branch"; exit 1; }

log() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }

log "System update and base packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get -yq upgrade
apt-get -yq install ca-certificates curl git ufw fail2ban unattended-upgrades jq openssl

log "Automatic security updates"
dpkg-reconfigure -f noninteractive unattended-upgrades

log "Docker Engine (official repository)"
if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get -yq install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

log "Firewall: only SSH, HTTP, HTTPS"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

log "SSH hardening: keys only"
install -d /etc/ssh/sshd_config.d
cat > /etc/ssh/sshd_config.d/10-ccc.conf <<'SSH'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
SSH
systemctl reload ssh || systemctl reload sshd || true

log "Application code"
if [[ -d "$APP_DIR/.git" ]]; then
  git -C "$APP_DIR" fetch --quiet origin "$BRANCH" && git -C "$APP_DIR" checkout --quiet --detach FETCH_HEAD
else
  git clone --quiet --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi

ENV_FILE="$APP_DIR/infra/compose/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  log "Generating $ENV_FILE with random secrets"
  umask 077
  cat > "$ENV_FILE" <<ENV
CCC_ENV=$ENV_NAME
CCC_VERSION=$(git -C "$APP_DIR" rev-parse --short HEAD)
CCC_SITE_ADDRESS=$DOMAIN
CCC_DB_NAME=ccc
CCC_DB_OWNER=ccc_owner
CCC_DB_OWNER_PASSWORD=$(openssl rand -hex 32)
CCC_APP_DB_PASSWORD=$(openssl rand -hex 32)
CCC_JWT_SECRET=$(openssl rand -hex 48)
CCC_COOKIE_SECURE=true
CCC_API_DOCS_ENABLED=false
CCC_STORAGE_BACKEND=local
CCC_CADDY_EXTRA_DIR=/etc/ccc/caddy-extra
ENV
fi
install -d -m 0755 /etc/ccc/caddy-extra

log "Building and starting the stack (first build takes a few minutes)"
cd "$APP_DIR/infra/compose"
docker compose up -d --build --wait --wait-timeout 300

log "Waiting for HTTPS on https://$DOMAIN/healthz"
for i in $(seq 1 30); do
  if curl -fsS "https://$DOMAIN/healthz" >/dev/null 2>&1; then echo "HTTPS ok"; break; fi
  sleep 5
done

log "First administrator"
ADMIN_PW="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-14)Aa1"
if docker compose exec -T -e CCC_SEED_ADMIN_PASSWORD="$ADMIN_PW" api python -m app.seed admin admin \
   | grep -q "admin created"; then
  ADMIN_CREATED=1
else
  ADMIN_CREATED=0
fi

if [[ $DEMO -eq 1 ]]; then
  DEMO_PW="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-14)Dd1"
  docker compose exec -T -e CCC_DEMO_PASSWORD="$DEMO_PW" api python -m app.seed demo
fi

log "Automatic deployment timer (deploys $BRANCH only after CI is green)"
install -m 0755 "$APP_DIR/infra/scripts/update.sh" /usr/local/bin/ccc-update
# A test server (feature branch, fictional data) deploys new commits at once; main waits for all checks.
GATE=all; INTERVAL=10min
[[ "$BRANCH" != "main" ]] && { GATE=fast; INTERVAL=2min; }
cat > /etc/systemd/system/ccc-update.service <<UNIT
[Unit]
Description=Company Control Chiajna – deploy new commits from $BRANCH after CI passed
After=docker.service network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/bin/ccc-update $APP_DIR $BRANCH $GATE
UNIT
cat > /etc/systemd/system/ccc-update.timer <<UNIT
[Unit]
Description=Check for new Company Control Chiajna releases every $INTERVAL
[Timer]
OnBootSec=5min
OnUnitActiveSec=$INTERVAL
RandomizedDelaySec=60
[Install]
WantedBy=timers.target
UNIT

log "Nightly database backup (kept 14 days)"
install -m 0755 "$APP_DIR/infra/scripts/backup.sh" /usr/local/bin/ccc-backup
cat > /etc/systemd/system/ccc-backup.service <<UNIT
[Unit]
Description=Company Control Chiajna – nightly backup
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/bin/ccc-backup $APP_DIR
UNIT
cat > /etc/systemd/system/ccc-backup.timer <<'UNIT'
[Unit]
Description=Nightly Company Control Chiajna backup
[Timer]
OnCalendar=*-*-* 02:30:00
Persistent=true
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now ccc-update.timer ccc-backup.timer

log "Done"
echo "URL:            https://$DOMAIN"
if [[ $ADMIN_CREATED -eq 1 ]]; then
  echo "Administrator:  admin"
  echo "Temp password:  $ADMIN_PW   (shown only now; you must change it at first sign-in)"
fi
if [[ $DEMO -eq 1 ]]; then
  echo "Fictional demo users: demo.admin, demo.logistica, demo.receptie, demo.comercial,"
  echo "                      demo.sofer, demo.paza, demo.paza2, demo.livrare, demo.aprobator"
  echo "Demo password:  $DEMO_PW   (shown only now)"
fi
