#!/usr/bin/env bash
# Run Company Control Chiajna locally (Ubuntu laptop) with FICTIONAL demo users.
#   bash infra/scripts/demo-local.sh        -> http://localhost:8080
# Uses throw-away random secrets stored only in infra/compose/.env (git-ignored).
set -euo pipefail
cd "$(dirname "$0")/../compose"

if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  echo "==> Installing Docker (asks for your sudo password)"
  sudo apt-get update -q
  sudo apt-get install -yq docker.io docker-compose-v2 || sudo apt-get install -yq docker.io docker-compose-plugin
  sudo usermod -aG docker "$USER" || true
fi
DOCKER="docker"
docker info >/dev/null 2>&1 || DOCKER="sudo docker"

if [[ ! -f .env ]]; then
  cat > .env <<ENV
CCC_ENV=development
CCC_COOKIE_SECURE=false
CCC_SITE_ADDRESS=:80
CCC_HTTP_PORT=8080
CCC_HTTPS_PORT=8443
CCC_DB_OWNER_PASSWORD=$(openssl rand -hex 24)
CCC_APP_DB_PASSWORD=$(openssl rand -hex 24)
CCC_JWT_SECRET=$(openssl rand -hex 32)
ENV
fi

echo "==> Building and starting (first time: a few minutes)"
$DOCKER compose up -d --build --wait --wait-timeout 300

DEMO_PW="Demo-$(openssl rand -hex 3)-Parola1"
if $DOCKER compose exec -T -e CCC_DEMO_PASSWORD="$DEMO_PW" api python -m app.seed demo >/dev/null; then
  if [[ ! -f .demo-password ]]; then echo "$DEMO_PW" > .demo-password; fi
fi

cat <<MSG

Company Control Chiajna rulează local:  http://localhost:8080
Utilizatori demo (fictivi): demo.admin, demo.logistica, demo.receptie, demo.comercial,
                            demo.sofer, demo.paza, demo.livrare, demo.aprobator
Parola demo:  $(cat .demo-password)

Oprire:   cd infra/compose && docker compose down
Ștergere completă a datelor demo:  docker compose down -v && rm .env .demo-password
MSG
