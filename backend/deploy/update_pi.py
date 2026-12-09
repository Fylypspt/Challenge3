import io
import re
import secrets
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

PI = "hugo@greenfactory"
ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / "backend" / ".env"
SIM_MACHINES = [
    "sim_conveyor_25", "sim_conveyor_26", "sim_conveyor_27", "sim_conveyor_28",
    "sim_conveyor_29", "sim_conveyor_30", "sim_conveyor_31", "sim_conveyor_32",
    "sim_furnace_13", "sim_furnace_14", "sim_furnace_15", "sim_furnace_16",
    "sim_hydraulic_press_1", "sim_hydraulic_press_2", "sim_hydraulic_press_3", "sim_hydraulic_press_4",
    "sim_water_pump_1",
]
SKIP_DIRS = {".venv", "node_modules", "__pycache__", ".pytest_cache", ".git"}
SKIP_FILES = {".env", "passwd"}
ARCHIVE = "gf-update.tgz"


def new_password() -> str:
    while True:
        password = secrets.token_urlsafe(24)
        if not password.startswith("-"):
            return password


def sim_passwords() -> dict[str, str]:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    values = {}
    for line in lines:
        key, _, value = line.partition("=")
        if value and not key.lstrip().startswith("#"):
            values[key.strip()] = value.strip()
    passwords, new = {}, {}
    for machine in SIM_MACHINES:
        key = f"MQTT_PASSWORD_{machine.upper()}"
        if not values.get(key):
            new[key] = new_password()
        passwords[machine] = values.get(key) or new[key]
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,}", passwords[machine]):
            sys.exit(f"{key} in backend/.env has characters the Pi script does not accept")
    if new:
        kept = [line for line in lines if line.partition("=")[0].strip() not in new]
        kept += [f"{key}={value}" for key, value in new.items()]
        ENV_FILE.write_text("\n".join(kept) + "\n", encoding="utf-8")
        print(f"New passwords in backend/.env for {', '.join(new)} (never commit this file)")
    return passwords


def skipped(relative: Path) -> bool:
    name = relative.name
    return bool(set(relative.parts) & SKIP_DIRS) or name in SKIP_FILES or ".db" in name


def add_file(tar: tarfile.TarFile, name: str, data: bytes, mode: int) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = mode
    tar.addfile(info, io.BytesIO(data))


def make_archive(path: Path, passwords: dict[str, str]) -> int:
    count = 0
    with tarfile.open(path, "w:gz") as tar:
        for folder in ("backend", "dashboard"):
            for file in sorted((ROOT / folder).rglob("*")):
                relative = file.relative_to(ROOT)
                if file.is_dir() or skipped(relative):
                    continue
                data = file.read_bytes()
                try:
                    data.decode("utf-8")
                    data = data.replace(b"\r\n", b"\n")
                except UnicodeDecodeError:
                    pass
                add_file(tar, relative.as_posix(), data, 0o755 if file.suffix == ".sh" else 0o644)
                count += 1
        lines = "".join(f"{machine}={password}\n" for machine, password in passwords.items())
        add_file(tar, "backend/.sim-passwords", lines.encode(), 0o600)
    return count


def main() -> None:
    dist = ROOT / "dashboard" / "dist" / "index.html"
    if not dist.exists():
        sys.exit("dashboard/dist is missing. Build it first: cd dashboard, npm ci, npm run build")
    newest_source = max(f.stat().st_mtime for f in (ROOT / "dashboard" / "src").rglob("*") if f.is_file())
    if newest_source > dist.stat().st_mtime:
        sys.exit("dashboard/src changed after the last build. Build it again: cd dashboard, npm run build")

    passwords = sim_passwords()
    with tempfile.TemporaryDirectory() as folder:
        count = make_archive(Path(folder) / ARCHIVE, passwords)
        print(f"Copying {count} files to {PI}")
        if subprocess.run(["scp", "-q", ARCHIVE, f"{PI}:{ARCHIVE}"], cwd=folder).returncode != 0:
            sys.exit("Copying failed. Is the Pi on and is Tailscale connected?")

    steps = (
        f"mkdir -p ~/gf-update && tar -xzf ~/{ARCHIVE} -C ~/gf-update backend/deploy/update-pi.sh"
        f" && sudo bash ~/gf-update/backend/deploy/update-pi.sh ~/{ARCHIVE}; status=$?; rm -rf ~/gf-update; exit $status"
    )
    print("Updating the Pi. Type the password of the Pi user when sudo asks for it.")
    result = subprocess.run(["ssh", "-t", PI, steps])
    if result.returncode == 0:
        print("\nPi updated. Restart roblox_bridge/run.py so it also logs in the new machines.")
    else:
        print(f"\nSomething failed on the Pi (exit code {result.returncode}), see the lines above.")
        sys.exit(result.returncode)


if __name__ == "__main__":
    main()
