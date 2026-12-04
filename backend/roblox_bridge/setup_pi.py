"""One time setup for the Roblox bridge. Run it on the laptop (VS Code: Run Python File).

1. Makes a random MQTT password for every simulated machine and writes it to backend/.env
2. Logs in to the Pi with SSH (your key) and:
   - adds the same users to Mosquitto (/etc/mosquitto/passwd)
   - opens port 8883 on Tailscale for this laptop only
   - shows the names in the broker certificate, so we know which --host to use
sudo on the Pi asks for the password of the Pi user, type it in the terminal.
"""

import re
import secrets
import subprocess
import sys
from pathlib import Path

PI = "hugo@greenfactory"
LAPTOP_TAILSCALE_IP = "100.124.46.53"
MACHINES = ["sim_furnace_1", "sim_conveyor_1", "sim_furnace_2", "sim_conveyor_2"]
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def new_password() -> str:
    while True:
        password = secrets.token_urlsafe(24)
        if not password.startswith("-"):
            return password


def update_env(passwords: dict[str, str]) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    keys = {f"MQTT_PASSWORD_{machine.upper()}": password for machine, password in passwords.items()}
    kept = [line for line in lines if line.split("=", 1)[0].strip() not in keys]
    if kept and kept[-1].strip():
        kept.append("")
    kept.append("# Roblox bridge, made by roblox_bridge/setup_pi.py")
    kept += [f"{key}={value}" for key, value in keys.items()]
    ENV_FILE.write_text("\n".join(kept) + "\n", encoding="utf-8")
    print(f"Wrote {len(keys)} passwords to {ENV_FILE} (never commit this file)")


def main() -> None:
    passwords = {machine: new_password() for machine in MACHINES}
    for password in passwords.values():
        assert re.fullmatch(r"[A-Za-z0-9_-]+", password)
    update_env(passwords)

    steps = ["sudo -v"]
    steps += [f"sudo mosquitto_passwd -b /etc/mosquitto/passwd {machine} '{password}'" for machine, password in passwords.items()]
    steps += [
        "sudo chown root:mosquitto /etc/mosquitto/passwd",
        "sudo chmod 640 /etc/mosquitto/passwd",
        "sudo systemctl restart mosquitto",
        "echo 'Mosquitto users added, Mosquitto restarted:' $(systemctl is-active mosquitto)",
        f"sudo ufw allow in on tailscale0 from {LAPTOP_TAILSCALE_IP} to any port 8883 proto tcp comment 'Roblox bridge'",
        "echo 'Names in the broker certificate:'",
        "sudo openssl x509 -in /etc/mosquitto/certs/broker.crt -noout -ext subjectAltName",
    ]
    print(f"Connecting to {PI}. Type the password of the Pi user when sudo asks for it.")
    result = subprocess.run(["ssh", "-t", PI, " && ".join(steps)])
    if result.returncode == 0:
        print("\nSetup done. Now run roblox_bridge/run.py")
    else:
        print(f"\nSomething failed on the Pi (exit code {result.returncode}). Run this file again.")
        sys.exit(result.returncode)


if __name__ == "__main__":
    main()
