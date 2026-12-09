set -euo pipefail

APP_USER="${SUDO_USER:?run this with sudo}"
HOME_DIR="/home/$APP_USER"
APP="$HOME_DIR/Challenge3"
BACKEND="$APP/backend"
BACKUPS="$HOME_DIR/gf-backups"
ARCHIVE="${1:?give the path of the code archive}"
as_user() { sudo -u "$APP_USER" "$@"; }
stamp=$(date +%Y%m%d-%H%M%S)

echo "1/7 Backup of the database and the old code"
as_user mkdir -p "$BACKUPS"
if [ -f "$BACKEND/greenfactory.db" ]; then
    as_user python3 -c 'import sqlite3, sys; sqlite3.connect(sys.argv[1]).backup(sqlite3.connect(sys.argv[2]))' \
        "$BACKEND/greenfactory.db" "$BACKUPS/greenfactory-$stamp.db"
fi
as_user tar -czf "$BACKUPS/code-$stamp.tgz" -C "$APP" --exclude=.venv --exclude=node_modules \
    --exclude='*.db*' --exclude=.env --exclude=passwd backend dashboard
if [ -f /etc/systemd/system/greenfactory.service ]; then
    cp /etc/systemd/system/greenfactory.service "$BACKUPS/greenfactory-$stamp.service"
fi
echo "   in $BACKUPS ($stamp)"

echo "2/7 New code"
as_user tar -xzf "$ARCHIVE" -C "$APP"

echo "3/7 Python packages"
as_user "$BACKEND/.venv/bin/pip" install -q -r "$BACKEND/requirements.txt"

echo "4/7 Login secret"
secret_length=$(python3 - "$BACKEND/.env" <<'EOF'
import sys
for line in open(sys.argv[1], encoding="utf-8"):
    key, _, value = line.strip().partition("=")
    if key == "JWT_SECRET":
        print(len(value.strip().strip('"').strip("'").encode()))
        break
else:
    print(0)
EOF
)
if [ "$secret_length" -lt 32 ]; then
    as_user sed -i '/^JWT_SECRET=/d' "$BACKEND/.env"
    if [ -n "$(tail -c1 "$BACKEND/.env")" ]; then echo | as_user tee -a "$BACKEND/.env" >/dev/null; fi
    echo "JWT_SECRET=$(python3 -c 'import secrets; print(secrets.token_hex(32))')" | as_user tee -a "$BACKEND/.env" >/dev/null
    echo "   too short, made a new one"
else
    echo "   long enough, kept it"
fi

echo "5/7 Mosquitto users of the Roblox simulation"
SIM_FILE="$BACKEND/.sim-passwords"
if [ -f "$SIM_FILE" ]; then
    while IFS='=' read -r machine password; do
        if [[ "$machine" =~ ^sim_[a-z0-9_]{1,28}$ && "$password" =~ ^[A-Za-z0-9_-]{16,}$ ]]; then
            mosquitto_passwd -b /etc/mosquitto/passwd "$machine" "$password"
            echo "   $machine"
        fi
    done < "$SIM_FILE"
    mapfile -t users < <(cut -d: -f1 /etc/mosquitto/passwd)
    for user in "${users[@]}"; do
        if [[ "$user" == sim_* ]] && ! grep -q "^$user=" "$SIM_FILE"; then
            mosquitto_passwd -D /etc/mosquitto/passwd "$user"
            echo "   removed $user"
        fi
    done
    rm -f "$SIM_FILE"
    chown root:mosquitto /etc/mosquitto/passwd
    chmod 640 /etc/mosquitto/passwd
    systemctl restart mosquitto
else
    echo "   none sent, nothing changed"
fi

echo "6/7 nginx"
if command -v nginx >/dev/null 2>&1; then
    printf 'server_tokens off;\n' > /etc/nginx/conf.d/greenfactory-hardening.conf
    if ! nginx -t >/dev/null 2>&1; then
        rm -f /etc/nginx/conf.d/greenfactory-hardening.conf
        echo "   version already hidden or config problem, left as it was"
    else
        echo "   nginx version hidden"
    fi
    if [ -L /etc/nginx/sites-enabled/default ] && ! grep -q proxy_pass /etc/nginx/sites-enabled/default; then
        mv /etc/nginx/sites-enabled/default "$BACKUPS/nginx-default-site-$stamp"
        if nginx -t >/dev/null 2>&1; then
            echo "   nginx welcome page removed"
        else
            mv "$BACKUPS/nginx-default-site-$stamp" /etc/nginx/sites-enabled/default
            echo "   welcome page kept, nginx needs it"
        fi
    fi
    nginx -t >/dev/null 2>&1 && systemctl reload nginx
else
    echo "   nginx not found, skipped"
fi

echo "7/7 FastAPI service"
sed "s#/home/pi/#$HOME_DIR/#g; s#^User=pi#User=$APP_USER#" "$BACKEND/deploy/greenfactory.service" \
    > /etc/systemd/system/greenfactory.service
systemctl daemon-reload
systemctl restart greenfactory
for _ in $(seq 1 30); do
    if systemctl is-active -q greenfactory && python3 -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2)' 2>/dev/null; then
        break
    fi
    sleep 1
done
health=$(python3 - <<'EOF'
import urllib.error, urllib.request
try:
    print(urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=3).read().decode())
except urllib.error.HTTPError as error:
    print(error.read().decode())
except Exception as error:
    print(f"no answer ({error})")
EOF
)

echo
echo "Mosquitto: $(systemctl is-active mosquitto)"
echo "FastAPI:   $(systemctl is-active greenfactory)"
echo "Health:    $health"
if ! systemctl is-active -q greenfactory; then
    echo
    echo "FastAPI did not start. Last lines of its log:"
    journalctl -u greenfactory -n 30 --no-pager
    echo
    echo "To go back: tar -xzf $BACKUPS/code-$stamp.tgz -C $APP"
    echo "and copy $BACKUPS/greenfactory-$stamp.db back to $BACKEND/greenfactory.db, then restart greenfactory"
    exit 1
fi
rm -f "$ARCHIVE"
echo "Done. Everyone has to log in again on the dashboard."