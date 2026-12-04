"""Starts the Roblox bridge with the Python of backend/.venv (VS Code: Run Python File).
Stop it with Ctrl+C in the terminal."""

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
HOST = "greenfactory"
CA_FILE = Path.home() / "gf-ca" / "ca.crt"

python = BACKEND / ".venv" / "Scripts" / "python.exe"
if not python.exists():
    python = BACKEND / ".venv" / "bin" / "python"
if not python.exists():
    python = Path(sys.executable)
if not CA_FILE.exists():
    sys.exit(f"CA certificate not found: {CA_FILE}")

try:
    subprocess.run([str(python), "-m", "roblox_bridge", "--host", HOST, "--cafile", str(CA_FILE)], cwd=BACKEND)
except KeyboardInterrupt:
    pass
