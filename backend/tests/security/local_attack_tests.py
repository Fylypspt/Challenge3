import json
import os
import secrets
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from argparse import Namespace
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)
os.environ["JWT_SECRET"] = secrets.token_hex(32)
os.environ.setdefault("MQTT_PASSWORD", "unused")
if os.name == "nt":
    os.system("")

import core.config

TEMP = Path(tempfile.mkdtemp(prefix="gf-attack-"))
core.config.DATABASE_FILE = TEMP / "attack-test.db"

import uvicorn

import main
from core.auth import password_hash
from core.database import add_user, create_tables
from roblox_bridge.__main__ import BRIDGE_HEADER, Bridge, start_servers

YELLOW, GREEN, RED, CYAN, GRAY, BOLD, END = "\033[33m", "\033[32m", "\033[31m", "\033[36m", "\033[90m", "\033[1m", "\033[0m"
results: list[tuple[str, bool]] = []


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT = free_port()
BASE = f"http://127.0.0.1:{PORT}"
OWN_ORIGIN = BASE


def request(method: str, path: str, body=None, cookie=None, pc="10.0.0.20", origin=OWN_ORIGIN, base=BASE, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("X-Forwarded-For", pc)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if origin:
        req.add_header("Origin", origin)
    if cookie:
        req.add_header("Cookie", f"access_token={cookie}")
    for name, value in (headers or {}).items():
        req.add_header(name, value)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.headers, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read().decode()


def cookie_from(headers) -> str | None:
    for value in headers.get_all("Set-Cookie") or []:
        if value.startswith("access_token=") and not value.startswith("access_token=\"\""):
            return value.split(";", 1)[0].split("=", 1)[1]
    return None


def detail(text: str) -> str:
    try:
        data = json.loads(text)
        return data.get("detail") or data.get("error") or text
    except (json.JSONDecodeError, AttributeError):
        return text[:80]


def attack(title: str) -> None:
    print(f"\n{BOLD}{CYAN}{len(results) + 1:>2}. {title}{END}")


def step(text: str) -> None:
    print(f"    {YELLOW}attacker:{END} {text}")


def answer(text: str) -> None:
    print(f"    {GRAY}system:  {END} {text}")


def verdict(blocked: bool, why: str, word_ok: str = "BLOCKED") -> None:
    results.append((why, blocked))
    if blocked:
        print(f"    {GREEN}{word_ok}{END}  {why}")
    else:
        print(f"    {RED}NOT {word_ok}{END}  expected: {why}")


def start_backend() -> None:
    create_tables()
    add_user("manager", password_hash.hash("Manager-Pass-2026"), "manager")
    add_user("operator", password_hash.hash("Operator-Pass-2026"), "operator")
    main.app.state.mqtt = None
    config = uvicorn.Config(main.app, host="127.0.0.1", port=PORT, log_level="error", lifespan="off",
                            proxy_headers=True, forwarded_allow_ips="127.0.0.1")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return
        time.sleep(0.05)
    raise SystemExit("The backend did not start")


def login(username: str, password: str, pc: str = "10.0.0.20"):
    status, headers, text = request("POST", "/login", {"username": username, "password": password}, pc=pc)
    return status, cookie_from(headers), text


def sql_injection() -> None:
    attack("SQL injection in the login form")
    step("username  manager' OR '1'='1' --   password  anything")
    status, _, text = request("POST", "/login", {"username": "manager' OR '1'='1' --", "password": "anything"}, pc="10.0.0.67")
    answer(f"{status} {detail(text)}")
    verdict(status == 401, "the query uses parameters, the text is only a strange username")


def brute_force() -> None:
    attack("Guess the manager password (brute force)")
    status = 0
    for attempt in range(1, 7):
        status, _, text = request("POST", "/login", {"username": "manager", "password": f"guess{attempt}"}, pc="10.0.0.66")
        step(f"try {attempt} from PC 10.0.0.66 with password guess{attempt}")
        answer(f"{status} {detail(text)}")
    real_status, _, _ = login("manager", "Manager-Pass-2026", pc="10.0.0.20")
    answer(f"the real manager on PC 10.0.0.20 logs in: {real_status}")
    verdict(status == 429 and real_status == 200, "the attacking PC is locked out, the manager can still work")


def stolen_cookie_after_logout() -> None:
    attack("Use a stolen login cookie after the user logged out")
    status, cookie, _ = login("operator", "Operator-Pass-2026", pc="10.0.0.21")
    answer(f"operator logs in: {status}, the attacker copies the cookie")
    status, _, _ = request("GET", "/me", cookie=cookie, pc="10.0.0.66")
    step(f"GET /me with the copied cookie while the operator is logged in: {status}")
    status, _, _ = request("POST", "/logout", cookie=cookie, pc="10.0.0.21")
    answer(f"operator logs out: {status}")
    status, _, text = request("GET", "/me", cookie=cookie, pc="10.0.0.66")
    step("GET /me with the same copied cookie")
    answer(f"{status} {detail(text)}")
    verdict(status == 401, "log out ends the session on the server, the old cookie is dead")


def forged_token() -> None:
    attack("Change the role inside the token to manager")
    import jwt
    _, cookie, _ = login("operator", "Operator-Pass-2026", pc="10.0.0.21")
    payload = jwt.decode(cookie, options={"verify_signature": False})
    payload["role"] = "manager"
    forged = jwt.encode(payload, "a-secret-the-attacker-made-up-himself-0000", algorithm="HS256")
    step("decode the operator token, set role to manager, sign it again with a made up secret")
    status, _, text = request("GET", "/audit-log", cookie=forged, pc="10.0.0.66")
    answer(f"GET /audit-log: {status} {detail(text)}")
    unsigned = jwt.encode(payload, None, algorithm="none")
    step("same token with algorithm none (no signature)")
    status2, _, text2 = request("GET", "/audit-log", cookie=unsigned, pc="10.0.0.66")
    answer(f"GET /audit-log: {status2} {detail(text2)}")
    verdict(status == 401 and status2 == 401, "only tokens signed with the secret on the Pi are accepted")


def operator_does_manager_work() -> None:
    attack("An operator account changes the electricity price")
    _, cookie, _ = login("operator", "Operator-Pass-2026", pc="10.0.0.21")
    step("PUT /settings {price_eur_per_kwh: 0.01} with the operator cookie")
    status, _, text = request("PUT", "/settings", {"price_eur_per_kwh": 0.01}, cookie=cookie, pc="10.0.0.21")
    answer(f"{status} {detail(text)}")
    verdict(status == 403, "the role is checked on the server for every manager route")


def other_website() -> None:
    attack("A different website sends a request with the manager's browser (CSRF)")
    _, cookie, _ = login("manager", "Manager-Pass-2026", pc="10.0.0.20")
    step("PUT /settings from https://evil.example while the manager is logged in")
    status, _, text = request("PUT", "/settings", {"price_eur_per_kwh": 0.01}, cookie=cookie, pc="10.0.0.20",
                              origin="https://evil.example")
    answer(f"{status} {detail(text)}")
    verdict(status == 403, "writes from another origin are refused, and the cookie is SameSite=Strict")


def api_map() -> None:
    attack("Look for the API documentation to map every endpoint")
    codes = []
    for path in ("/docs", "/redoc", "/openapi.json"):
        status, _, _ = request("GET", path, pc="10.0.0.66", origin=None)
        codes.append(status)
        step(f"GET {path}")
        answer(str(status))
    verdict(all(code == 404 for code in codes), "the docs are off unless SHOW_API_DOCS=1 is set")


def health_leak() -> None:
    attack("Read internal details from /health")
    status, _, text = request("GET", "/health", pc="10.0.0.66", origin=None)
    step("GET /health")
    answer(f"{status} {text}")
    verdict(set(json.loads(text)) == {"status"}, "only ok or problem, no broker, file or error details")


def clickjacking() -> None:
    attack("Put the dashboard in a hidden frame on another page (clickjacking)")
    _, headers, _ = request("GET", "/", pc="10.0.0.66", origin=None)
    step("GET / and read the headers the browser would follow")
    for name in ("X-Frame-Options", "Content-Security-Policy", "X-Content-Type-Options", "Referrer-Policy"):
        value = headers.get(name) or "missing"
        answer(f"{name}: {value if len(value) < 70 else value[:67] + '...'}")
    csp = headers.get("Content-Security-Policy") or ""
    verdict(headers.get("X-Frame-Options") == "DENY" and "frame-ancestors 'none'" in csp,
            "browsers refuse to show the dashboard inside a frame")


def audit_trail() -> None:
    attack("Check that the attacks left a trace")
    _, cookie, _ = login("manager", "Manager-Pass-2026", pc="10.0.0.20")
    _, _, text = request("GET", "/audit-log?limit=100", cookie=cookie, pc="10.0.0.20")
    entries = json.loads(text)
    failed = [e for e in entries if e["action"].startswith("failed log in")]
    outs = [e for e in entries if e["action"].startswith("log out")]
    step("manager opens the audit log")
    for entry in [e for e in entries if e["action"].startswith(("failed", "log out"))][:4]:
        answer(f"{entry['ts']}  {entry['username'][:24]:<24} {entry['action']}  {entry['result']}")
    answer(f"{len(failed)} failed log ins and {len(outs)} log out in total")
    verdict(len(failed) >= 6 and len(outs) >= 1, "failed log ins and log outs are stored with the IP address", "LOGGED")


def bridge_attacks() -> None:
    attack("Send fake machine data to the Roblox bridge")
    bridge_port = free_port()
    servers = start_servers(Bridge(Namespace()), bridge_port)
    bridge = f"http://127.0.0.1:{bridge_port}"
    good = {BRIDGE_HEADER: "roblox"}
    fake = {"machine_id": "furnace_1", "machine_type": "furnace", "state": "idle", "power_w": 0.0, "voltage_v": 400.0,
            "current_a": 0.0, "power_factor": 0.9, "is_product_detected": False, "is_estop_pressed": False}
    nan = {**fake, "machine_id": "sim_furnace_1", "power_w": "NaN"}
    checks = []

    step("POST /status without the bridge header")
    status, _, text = request("POST", "/status", {"messages": [fake]}, base=bridge, origin=None, pc="127.0.0.1")
    answer(f"{status} {detail(text)}")
    checks.append(status == 403)

    step("POST /status from a web page in the browser (Origin header)")
    status, _, text = request("POST", "/status", {"messages": [fake]}, base=bridge, origin="https://evil.example",
                              pc="127.0.0.1", headers=good)
    answer(f"{status} {detail(text)}")
    checks.append(status == 403)

    step("pretend to be the real furnace_1, then send power_w NaN")
    status, _, text = request("POST", "/status", {"messages": [fake, nan]}, base=bridge, origin=None,
                              pc="127.0.0.1", headers=good)
    skipped = json.loads(text).get("skipped", {})
    for machine_id, problem in skipped.items():
        answer(f"{machine_id}: skipped, {problem}")
    checks.append(status == 200 and len(skipped) == 2)

    lan_ip = None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            lan_ip = s.getsockname()[0]
    except OSError:
        pass
    if lan_ip and not lan_ip.startswith("127."):
        step(f"connect to the bridge from the network ({lan_ip}:{bridge_port})")
        try:
            socket.create_connection((lan_ip, bridge_port), timeout=2).close()
            answer("connected")
            checks.append(False)
        except OSError:
            answer("connection refused, the bridge only listens on 127.0.0.1 and ::1")
            checks.append(True)
    for server in servers:
        server.shutdown()
    verdict(all(checks), "only the simulation on this laptop can send, and only sim_ machines with valid numbers")


def main_run() -> None:
    print(f"{BOLD}GreenFactory attack tests{END}")
    print(f"{GRAY}Real backend code from this repo on 127.0.0.1:{PORT}, with a temporary database.")
    print(f"Requests come in the way nginx passes them on the Pi, with the IP of the PC in X-Forwarded-For.{END}")
    start_backend()
    for test in (sql_injection, brute_force, stolen_cookie_after_logout, forged_token, operator_does_manager_work,
                 other_website, api_map, health_leak, clickjacking, audit_trail, bridge_attacks):
        test()
    blocked = sum(1 for _, ok in results if ok)
    colour = GREEN if blocked == len(results) else RED
    print(f"\n{BOLD}{colour}{blocked} of {len(results)} checks passed{END}")


if __name__ == "__main__":
    main_run()
