#!/usr/bin/env bash
# Pull-based deployment: no deploy keys or server credentials are stored in GitHub.
# Deploys the tracked branch (default main; a test server may track a feature branch).
# GATE "all" (default, production): only when every GitHub check on that commit succeeded.
# GATE "fast" (test server only, fictional data): at once, unless a check already failed; the
#   full suite runs before each push and GitHub's checks finish later in parallel.
# Rolls back to the previous commit if the new version is not healthy.
set -euo pipefail
APP_DIR="${1:-/opt/ccc}"
BRANCH="${2:-main}"
GATE="${3:-all}"
if [[ "$GATE" == "fast" && "$BRANCH" == "main" ]]; then
  echo "The fast gate is for test servers only; using all checks for main"; GATE=all
fi
REPO="Adriancu91/company-control-chiajna"
cd "$APP_DIR"
exec 9>/run/ccc-update.lock
flock -n 9 || exit 0

git fetch --quiet origin "$BRANCH"
CURRENT=$(git rev-parse HEAD)
TARGET=$(git rev-parse FETCH_HEAD)
[[ "$CURRENT" == "$TARGET" ]] && exit 0

# Public API, no token needed for a public repository.
RUNS=$(curl -fsS -H "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/$REPO/commits/$TARGET/check-runs?per_page=100")
TOTAL=$(jq '.check_runs | length' <<<"$RUNS")
PENDING=$(jq '[.check_runs[] | select(.status != "completed")] | length' <<<"$RUNS")
BAD=$(jq '[.check_runs[] | select(.status == "completed" and (.conclusion != "success" and .conclusion != "skipped" and .conclusion != "neutral"))] | length' <<<"$RUNS")
if [[ "$GATE" == "all" && ( "$TOTAL" -eq 0 || "$PENDING" -gt 0 ) ]]; then
  echo "CI not finished for $TARGET (total=$TOTAL pending=$PENDING); waiting"; exit 0
fi
if [[ "$BAD" -gt 0 ]]; then
  echo "CI failed for $TARGET; not deploying"; exit 0
fi

deploy() {
  git checkout --quiet --detach "$1"
  sed -i "s/^CCC_VERSION=.*/CCC_VERSION=$(git rev-parse --short HEAD)/" infra/compose/.env
  (cd infra/compose && docker compose up -d --build --wait --wait-timeout 300)
}

echo "Deploying $TARGET (was $CURRENT)"
# `docker compose up --wait` returns non-zero unless every service is running/healthy
# (the API container has a /healthz health check).
if deploy "$TARGET"; then
  echo "Deployed $TARGET"
  docker image prune -f >/dev/null
  # keep this script in step with the deployed version
  install -m 0755 infra/scripts/update.sh /usr/local/bin/ccc-update
else
  echo "New version unhealthy; rolling back to $CURRENT"
  deploy "$CURRENT"
  exit 1
fi
