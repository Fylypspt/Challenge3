#!/usr/bin/env bash
# GreenFactory security tests, run on the Raspberry Pi.
# Used for the Validation file (SEC1 to SEC7, SEC12 and SR-13).
#
#   bash pi_security_tests.sh
#
# Every command is printed in yellow before it runs.
# Passwords are read from the .env file and are never printed.
# The output is also saved in ~/security-tests-<date>.log

set -u
BACKEND="$HOME/Challenge3/backend"
BROKER=10.42.0.1
T=/tmp/gf-test
LOG="$HOME/security-tests-$(date +%Y%m%d-%H%M).log"

h()   { printf '\n\033[1;36m################  %s  ################\033[0m\n' "$*"; }
run() { printf '\033[1;33m$ %s\033[0m\n' "$1"; eval "$1" 2>&1; }

sudo -v || exit 1
command -v tcpdump >/dev/null || sudo apt-get install -y tcpdump >/dev/null

# Load the MQTT password of conveyor_1 without printing it
set -a; source "$BACKEND/.env"; set +a
P="$MQTT_PASSWORD_CONVEYOR_1"

# Copy of our CA certificate that this user can read, and a fake CA that is not ours
sudo rm -rf "$T"; mkdir -p "$T"
sudo install -m 644 /etc/mosquitto/certs/ca.crt "$T/ca.crt"
CA="$T/ca.crt"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj "/CN=Fake CA" \
  -keyout "$T/fake-ca.key" -out "$T/fake-ca.crt" >/dev/null 2>&1
FAKE="$T/fake-ca.crt"
TLS="-h $BROKER -p 8883 --cafile $CA"

exec > >(tee -a "$LOG") 2>&1

h "GreenFactory security tests  $(date '+%d/%m/%Y %H:%M')  on $(hostname)"
for s in mosquitto greenfactory nginx ufw fail2ban chrony; do printf '%s: %s   ' "$s" "$(systemctl is-active $s)"; done; echo

h "SEC3  MQTT login (SR-04)"
run 'mosquitto_sub -h $BROKER -p 8883 -t "#" -W 5                        # no TLS'
run 'mosquitto_sub $TLS -t "#" -W 5                                      # TLS, no user'
run 'mosquitto_sub $TLS -u conveyor_1 -P wrong-password -t "#" -W 5      # TLS, wrong password'
run 'mosquitto_sub $TLS -u conveyor_1 -P "$P" -t factory/conveyor_1/command -W 3 -d   # TLS, right password'

h "SEC5  Certificate check, fake broker (SR-03)"
run 'mosquitto_sub -h $BROKER -p 8883 --cafile $FAKE -u conveyor_1 -P "$P" -t "#" -W 5   # broker not signed by the CA we trust'
run 'mosquitto_sub -h localhost -p 8883 --cafile $CA -u conveyor_1 -P "$P" -t "#" -W 5   # name not in the certificate'
run 'openssl s_client -connect $BROKER:8883 -CAfile $CA -verify_ip $BROKER -brief </dev/null 2>&1 | grep -E "Protocol|Ciphersuite|Peer cert|Verification"'
run 'sudo openssl x509 -in /etc/mosquitto/certs/broker.crt -noout -subject -issuer -enddate -ext subjectAltName,extendedKeyUsage'
run 'sudo openssl verify -CAfile $CA /etc/mosquitto/certs/broker.crt /etc/nginx/certs/dashboard.crt'
run 'sudo find /etc /home /root /opt /srv /tmp -name ca.key 2>/dev/null | wc -l          # 0 = the CA key is not on the Pi'

h "SEC4  ACL, a machine only uses its own topics (SR-05)"
run 'mosquitto_pub -V mqttv5 $TLS -u conveyor_1 -P "$P" -q 1 -t factory/furnace_1/status -m "{\"power_w\":0}"     # other machine'
run 'mosquitto_pub -V mqttv5 $TLS -u conveyor_1 -P "$P" -q 1 -t factory/conveyor_1/command -m "{\"action\":\"stop\"}"  # send a command'
run 'mosquitto_sub -V mqttv5 $TLS -u conveyor_1 -P "$P" -t "factory/furnace_1/#" -W 3                            # read other machine'
run 'mosquitto_sub -V mqttv5 $TLS -u conveyor_1 -P "$P" -t factory/conveyor_1/command -W 3 -d 2>&1 | grep -E "SUBACK|Subscribed|Timed"   # own topic'

h "SEC1  What an attacker on the network sees (SR-03)"
echo "Same message sent twice, once on the old port 1883 (no TLS) and once on 8883 (TLS), while tcpdump records."
echo "It goes to a topic conveyor_1 may not use, so the broker drops it and nothing reaches the database."
MSG='{"marker":"SNIFF-TEST-7731","power_w":1234}'
for port in 1883 8883; do
  sudo tcpdump -i lo -U -Z root -w "$T/port$port.pcap" "tcp port $port" </dev/null >/dev/null 2>&1 & TD=$!
  sleep 2
  if [ $port = 1883 ]; then mosquitto_pub -h 127.0.0.1 -p 1883 -u conveyor_1 -P "$P" -t factory/furnace_1/status -m "$MSG"
  else mosquitto_pub $TLS -u conveyor_1 -P "$P" -t factory/furnace_1/status -m "$MSG"; fi
  sleep 2; sudo kill $TD; wait $TD 2>/dev/null
done
run 'sudo tcpdump -r $T/port1883.pcap -A 2>/dev/null | grep -c SNIFF-TEST-7731     # message readable, no TLS'
run 'sudo tcpdump -r $T/port1883.pcap -A 2>/dev/null | grep -cF "$P"               # password readable, no TLS'
run 'sudo tcpdump -r $T/port8883.pcap -A 2>/dev/null | grep -c SNIFF-TEST-7731     # message readable, TLS'
run 'sudo tcpdump -r $T/port8883.pcap -A 2>/dev/null | grep -cF "$P"               # password readable, TLS'
run 'sudo tcpdump -r $T/port8883.pcap -nn -X "tcp[tcpflags] & tcp-push != 0" 2>/dev/null | tail -n 6'

h "SEC2  Which ports listen where (SR-01)"
run 'sudo ss -tln "( sport = :22 or sport = :443 or sport = :1883 or sport = :8000 or sport = :8883 )"'
run 'mosquitto_sub -h $BROKER -p 1883 -t "#" -W 3          # old MQTT port from the Wi-Fi address'
run 'curl -sS -m 3 http://$BROKER:8000/                    # FastAPI without nginx'
run 'systemctl cat greenfactory | grep ExecStart'

h "SEC6  Firewall (SR-01, SR-02)"
run 'sudo ufw status verbose'
run 'sudo iptables -S INPUT | head -n 5                      # ufw first, no ts-input chain from Tailscale'
run 'sudo tailscale debug prefs | grep -i netfilter         # 0 = Tailscale does not touch the firewall'
run 'sudo journalctl -k --since "-1h" --no-pager | grep "UFW BLOCK" | grep -oE "SRC=[^ ]+|DPT=[0-9]+" | paste - - | sort | uniq -c'

h "SEC7  HTTPS (SR-08)"
run 'curl -sS -o /dev/null -w "HTTP %{http_code}, certificate OK\n" --cacert $CA --resolve greenfactory:443:127.0.0.1 https://greenfactory/'
run 'curl -sS -o /dev/null --cacert $FAKE --resolve greenfactory:443:127.0.0.1 https://greenfactory/     # fake CA'
run 'grep -E "listen|ssl_protocols|proxy_pass" /etc/nginx/sites-enabled/greenfactory'
run 'grep -n "secure=True" $BACKEND/core/auth.py'

h "SR-04  Passwords are stored as hashes"
run 'sudo ls -l /etc/mosquitto/passwd /etc/mosquitto/acl /etc/mosquitto/certs/'
run 'sudo cut -c1-32 /etc/mosquitto/passwd | sed "s/$/.../"'
run 'sqlite3 $BACKEND/greenfactory.db "SELECT username, role, substr(password_hash,1,32) FROM users;"'

h "SEC12  SSH (SR-11)"
run 'sudo sshd -T | grep -E "^(pubkeyauthentication|passwordauthentication|kbdinteractiveauthentication|permitrootlogin) "'
run 'cut -d" " -f3 ~/.ssh/authorized_keys                 # who may log in'
run 'sudo journalctl -u ssh --since "-1h" --no-pager -o short | grep -E "Accepted publickey|authenticating user|preauth" | tail -n 4'
run 'sudo fail2ban-client status sshd'
run 'sudo grep -hE " (Ban|Unban) " /var/log/fail2ban.log | tail -n 4'

h "SR-13  Time server for the ESP32s"
run 'grep -v "^#" /etc/chrony/conf.d/greenfactory.conf'
run 'chronyc tracking | head -n 5'
run 'sudo ss -uln "( sport = :123 )"'

h "Done. Log saved in $LOG"
sudo rm -rf "$T"
