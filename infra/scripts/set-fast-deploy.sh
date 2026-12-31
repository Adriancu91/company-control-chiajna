#!/usr/bin/env bash
# One-time switch of a TEST server (fictional data) to fast deployment: a new commit on the
# tracked branch goes live within ~2 minutes instead of waiting for every GitHub check.
# Production (branch main) always keeps the full gate; update.sh refuses "fast" for main.
# Usage on the server: sudo bash set-fast-deploy.sh [/opt/ccc] [branch]
set -euo pipefail
APP_DIR="${1:-/opt/ccc}"
BRANCH="${2:-$(sed -n 's/^ExecStart=[^ ]* [^ ]* \([^ ]*\).*/\1/p' /etc/systemd/system/ccc-update.service)}"
[[ -n "$BRANCH" && "$BRANCH" != "main" ]] || { echo "Only for a test server tracking a feature branch"; exit 1; }
cd "$APP_DIR"
git fetch --quiet origin "$BRANCH"
git show FETCH_HEAD:infra/scripts/update.sh > /usr/local/bin/ccc-update
chmod 0755 /usr/local/bin/ccc-update
sed -i "s|^ExecStart=.*|ExecStart=/usr/local/bin/ccc-update $APP_DIR $BRANCH fast|" /etc/systemd/system/ccc-update.service
sed -i 's/^OnUnitActiveSec=.*/OnUnitActiveSec=2min/; s/^RandomizedDelaySec=.*/RandomizedDelaySec=10/' /etc/systemd/system/ccc-update.timer
systemctl daemon-reload
systemctl restart ccc-update.timer
echo "Fast deployment on for $BRANCH; deploying now..."
systemctl start ccc-update.service || true
journalctl -u ccc-update.service -n 5 --no-pager
