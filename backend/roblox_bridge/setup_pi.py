import re
import secrets
import subprocess
import sys
from pathlib import Path

PI = "hugo@greenfactory"
LAPTOP_TAILSCALE_IP = "100.124.46.53"
MACHINES = [
    "sim_conveyor_25", "sim_conveyor_26", "sim_conveyor_27", "sim_conveyor_28",
    "sim_conveyor_29", "sim_conveyor_30", "sim_conveyor_31", "sim_conveyor_32",
    "sim_furnace_13", "sim_furnace_14", "sim_furnace_15", "sim_furnace_16",
    "sim_hydraulic_press_1", "sim_hydraulic_press_2", "sim_hydraulic_press_3", "sim_hydraulic_press_4",
    "sim_water_pump_1",
]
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
