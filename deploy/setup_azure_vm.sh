#!/usr/bin/env bash
set -euo pipefail

# Idempotent Ubuntu 24.04 Azure VM setup script for X10 Investment Lab
# Usage: sudo bash deploy/setup_azure_vm.sh <azure-domain> [vercel-domain]

AZURE_DOMAIN="${1:-}"
VERCEL_DOMAIN="${2:-}"
APP_DIR="/opt/x10"

if [[ -z "$AZURE_DOMAIN" ]]; then
  echo "Usage: sudo bash $0 <azure-domain> [vercel-domain]"
  exit 1
fi

if [[ "$EUID" -ne 0 ]]; then
  echo "Please run as root (sudo)."
  exit 1
fi

echo "==> [1/7] Checking swap memory (target >= 8 GB if RAM < 12 GB)..."
TOTAL_RAM_MB=$(free -m | awk '/^Mem:/ {print $2}')
SWAP_MB=$(free -m | awk '/^Swap:/ {print $2}')
if [[ "$TOTAL_RAM_MB" -lt 12000 && "$SWAP_MB" -lt 8192 && ! -f /swapfile ]]; then
  fallocate -l 8G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q "^/swapfile " /etc/fstab || echo "/swapfile none swap sw 0 0" >> /etc/fstab
  echo "Created 8 GB /swapfile for the atomic EOD signal rebuild."
fi

echo "==> [2/7] Installing OS packages and Caddy..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip sqlite3 curl debian-keyring debian-archive-keyring apt-transport-https

if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq
  apt-get install -y -qq caddy
fi

echo "==> [3/7] Preparing Python virtual environment in ${APP_DIR}/.venv..."
cd "$APP_DIR"
python3 -m venv "${APP_DIR}/.venv"
"${APP_DIR}/.venv/bin/python" -m pip install --upgrade pip
"${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements-web.txt" beautifulsoup4 pyarrow
if [[ -f "${APP_DIR}/requirements-ssi.txt" ]]; then
  "${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements-ssi.txt"
fi

echo "==> [4/7] Creating launcher script & .env configuration..."
PUBLIC_ORIGINS="https://${AZURE_DOMAIN}"
if [[ -n "$VERCEL_DOMAIN" ]]; then
  PUBLIC_ORIGINS="${PUBLIC_ORIGINS},https://${VERCEL_DOMAIN}"
fi

if [[ ! -f "${APP_DIR}/.env" ]]; then
  cat > "${APP_DIR}/.env" <<EOF
PYTHONUNBUFFERED=1
PYTHONIOENCODING=utf-8
X10_PUBLIC_ORIGINS=${PUBLIC_ORIGINS}
X10_WS_PUBLIC_URL=wss://${AZURE_DOMAIN}/events
# Optional: fill in SSI FastConnect & Gemini keys below to enable Hybrid Realtime + AI
SSI_CONSUMER_ID=
SSI_CONSUMER_SECRET=
GEMINI_API_KEY=
EOF
  chmod 600 "${APP_DIR}/.env"
else
  grep -q "^X10_PUBLIC_ORIGINS=" "${APP_DIR}/.env" || echo "X10_PUBLIC_ORIGINS=${PUBLIC_ORIGINS}" >> "${APP_DIR}/.env"
  grep -q "^X10_WS_PUBLIC_URL=" "${APP_DIR}/.env" || echo "X10_WS_PUBLIC_URL=wss://${AZURE_DOMAIN}/events" >> "${APP_DIR}/.env"
fi

cat > "${APP_DIR}/deploy/run_x10_server.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
cd /opt/x10
ARGS=(--port 8870 --ws-port 8871 --data-dir /opt/x10/analysis_data)
MODE="${X10_LIVE_MODE:-iboard}"
if [[ "$MODE" == "ssi" && -n "${SSI_CONSUMER_ID:-}" && -n "${SSI_CONSUMER_SECRET:-}" ]]; then
  ARGS+=(--ssi)
elif [[ "$MODE" != "off" ]]; then
  ARGS+=(--iboard-live)
fi
exec /opt/x10/.venv/bin/python /opt/x10/web_platform.py "${ARGS[@]}"
EOF
chmod +x "${APP_DIR}/deploy/run_x10_server.sh"

echo "==> [5/7] Installing systemd units (x10-web, x10-eod, x10-db-maint)..."
cat > /etc/systemd/system/x10-web.service <<EOF
[Unit]
Description=X10 Investment Lab Web Platform & Open API
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${APP_DIR}
EnvironmentFile=${APP_DIR}/.env
ExecStart=${APP_DIR}/deploy/run_x10_server.sh
Restart=always
RestartSec=3
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/x10-eod.service <<EOF
[Unit]
Description=X10 Daily EOD Data Backfill, Signal Rebuild & Validation
After=network-online.target

[Service]
Type=oneshot
WorkingDirectory=${APP_DIR}
EnvironmentFile=${APP_DIR}/.env
ExecStart=${APP_DIR}/.venv/bin/python ${APP_DIR}/deploy/daily_eod_job.py --data-dir ${APP_DIR}/analysis_data --workers 8 --prune-realtime-days 7 --restart-service x10-web
EOF

cat > /etc/systemd/system/x10-eod.timer <<EOF
[Unit]
Description=Run X10 EOD Pipeline Mon-Fri 16:30 & 18:30 ICT

[Timer]
OnCalendar=Mon..Fri *-*-* 16:30:00 Asia/Ho_Chi_Minh
OnCalendar=Mon..Fri *-*-* 18:30:00 Asia/Ho_Chi_Minh
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat > /etc/systemd/system/x10-db-maint.service <<EOF
[Unit]
Description=X10 Weekly SQLite Vacuum & Realtime Pruning

[Service]
Type=oneshot
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/.venv/bin/python ${APP_DIR}/deploy/daily_eod_job.py --data-dir ${APP_DIR}/analysis_data --prune-only --prune-realtime-days 7 --vacuum-web-db --restart-service x10-web
EOF

cat > /etc/systemd/system/x10-db-maint.timer <<EOF
[Unit]
Description=Weekly SQLite Maintenance Sunday 03:00 ICT

[Timer]
OnCalendar=Sun *-*-* 03:00:00 Asia/Ho_Chi_Minh
Persistent=true

[Install]
WantedBy=timers.target
EOF

echo "==> [6/7] Configuring Caddy HTTPS reverse proxy for ${AZURE_DOMAIN}..."
sed "s/__AZURE_DOMAIN__/${AZURE_DOMAIN}/g" "${APP_DIR}/deploy/Caddyfile.template" > /etc/caddy/Caddyfile

systemctl daemon-reload
systemctl enable x10-web.service x10-eod.timer x10-db-maint.timer caddy.service
systemctl restart x10-web.service
systemctl restart caddy.service
systemctl start x10-eod.timer x10-db-maint.timer

echo "==> [7/7] Verifying local X10 endpoint..."
for i in {1..20}; do
  if curl -fsS "http://127.0.0.1:8870/v1/web/status" >/dev/null 2>&1; then
    echo "SUCCESS: X10 server is healthy at https://${AZURE_DOMAIN}"
    exit 0
  fi
  sleep 1
done
echo "WARNING: Server did not respond within 20s. Check: journalctl -u x10-web -n 50"
exit 1
