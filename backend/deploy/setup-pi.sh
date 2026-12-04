#!/usr/bin/env bash
# One-time setup of Green Factory on the Raspberry Pi. Run with:  sudo bash ~/Challenge3/backend/deploy/setup-pi.sh
set -euo pipefail

APP_USER="${SUDO_USER:?run this with sudo}"
BACKEND="/home/$APP_USER/Challenge3/backend"
as_user() { sudo -u "$APP_USER" "$@"; }

echo "1/6 Installing packages (takes a few minutes)"
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq mosquitto mosquitto-clients chrony python3-venv python3-dev git sqlite3 >/dev/null

echo "2/6 Python packages"
as_user python3 -m venv "$BACKEND/.venv"
as_user "$BACKEND/.venv/bin/pip" install -q --upgrade pip
as_user "$BACKEND/.venv/bin/pip" install -q -r "$BACKEND/requirements.txt"

echo "3/6 New passwords in .env"
if [ ! -f "$BACKEND/.env" ]; then
    new() { python3 -c "import secrets; print(secrets.token_urlsafe(24))"; }
    as_user bash -c "umask 077; cat > '$BACKEND/.env'" <<EOF
MQTT_PASSWORD=$(new)
JWT_SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
MQTT_PASSWORD_CONVEYOR_1=$(new)
MQTT_PASSWORD_FURNACE_1=$(new)
MQTT_PASSWORD_HYDRAULIC_PRESS_1=$(new)
MQTT_PASSWORD_WATER_PUMP_1=$(new)
EOF
else
    echo "   .env already exists, keeping it"
fi
set -a; source "$BACKEND/.env"; set +a

echo "4/6 Mosquitto"
# Keep existing broker accounts: -b adds or updates only the named user.
if [ ! -f /etc/mosquitto/passwd ]; then
    install -m 640 -o root -g mosquitto /dev/null /etc/mosquitto/passwd
fi
mosquitto_passwd -b /etc/mosquitto/passwd fastapi "$MQTT_PASSWORD"
mosquitto_passwd -b /etc/mosquitto/passwd conveyor_1 "$MQTT_PASSWORD_CONVEYOR_1"
mosquitto_passwd -b /etc/mosquitto/passwd furnace_1 "$MQTT_PASSWORD_FURNACE_1"
# The press and the pump are optional: only add them when their password is in .env,
# never with an empty password (an older .env does not have them)
for machine in hydraulic_press_1 water_pump_1; do
    variable="MQTT_PASSWORD_${machine^^}"
    if [ -n "${!variable:-}" ]; then
        mosquitto_passwd -b /etc/mosquitto/passwd "$machine" "${!variable}"
    fi
done
cp "$BACKEND/mosquitto/acl" /etc/mosquitto/acl
cp "$BACKEND/deploy/mosquitto-pi.conf" /etc/mosquitto/conf.d/greenfactory.conf
# root owns them, the mosquitto group may only read them
chown root:mosquitto /etc/mosquitto/passwd /etc/mosquitto/acl
chmod 640 /etc/mosquitto/passwd /etc/mosquitto/acl
systemctl enable -q mosquitto
systemctl restart mosquitto

echo "5/6 Time server for the ESP32s"
mkdir -p /etc/chrony/conf.d
cp "$BACKEND/deploy/chrony-greenfactory.conf" /etc/chrony/conf.d/greenfactory.conf
systemctl enable -q chrony
systemctl restart chrony

echo "6/6 FastAPI service"
sed "s#/home/pi/#/home/$APP_USER/#g; s#^User=pi#User=$APP_USER#" "$BACKEND/deploy/greenfactory.service" \
    > /etc/systemd/system/greenfactory.service
systemctl daemon-reload
systemctl enable -q --now greenfactory
sleep 3

echo
echo "Mosquitto: $(systemctl is-active mosquitto)"
echo "FastAPI:   $(systemctl is-active greenfactory)"
echo "Time:      $(systemctl is-active chrony)"
echo "Done. You can close this window."
