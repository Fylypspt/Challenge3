import asyncio
import base64
import contextlib
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_attack_tests as lab

from core import alerts, data_quality, live
from core.auth import password_hash
from core.database import add_user, db, remember_machine
from core.energy import is_repeat, step_energy_wh
from core.models import read_status
from core.settings import get_machine_settings

G, R, Y, C, GR, B, E = lab.GREEN, lab.RED, lab.YELLOW, lab.CYAN, lab.GRAY, lab.BOLD, lab.END
results: list[tuple[str, str]] = []
MANAGER = None


def title(code: str, text: str) -> None:
    print(f"\n{B}{C}{code}  {text}{E}")


def got(text: str) -> None:
    if len(text) > 88:
        text = text[:85] + "..."
    print(f"    {GR}result:{E} {text}")


def expect(ok: bool, text: str) -> bool:
    print(f"    {G + 'ok  ' if ok else R + 'FAIL'}{E}  {text}")
    return ok


def outcome(code: str, oks: list[bool], note: str = "") -> None:
    word = "PASS" if all(oks) else "PARTLY" if any(oks) else "FAIL"
    colour = G if word == "PASS" else Y if word == "PARTLY" else R
    results.append((code, word))
    print(f"    {B}{colour}{word}{E}  {note if word != 'PASS' else ''}")


def now(offset_s: float = 0) -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=offset_s)


def message(machine_id: str, machine_type: str, state: str, ts: datetime | None = None, **extra) -> dict:
    data = {
        "machine_id": machine_id, "machine_type": machine_type, "ts": (ts or now()).isoformat(),
        "state": state, "power_w": 1000.0, "voltage_v": 400.0, "current_a": 2.6, "power_factor": 0.95,
        "is_product_detected": False, "is_estop_pressed": False,
    }
    if machine_type == "conveyor":
        data.update(power_w=40.0, voltage_v=12.1, current_a=3.3, power_factor=1.0, belt_speed_pct=60)
    data.update(extra)
    return data


def read(data: dict, topic_id: str | None = None):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        status = read_status(f"factory/{topic_id or data['machine_id']}/status", json.dumps(data).encode())
    printed = out.getvalue().strip()
    reason = printed.split("(", 1)[1].rstrip(")") if "(" in printed else printed.split(": ", 1)[-1]
    return status, reason[:70]


def command(machine_id: str, action: str, cookie: str, pc: str = "10.0.0.20"):
    status, _, text = lab.request("POST", f"/machines/{machine_id}/command", {"action": action}, cookie=cookie, pc=pc)
    return status, lab.detail(text)


def settings(machine_id: str, body: dict, cookie: str | None, origin: str = lab.OWN_ORIGIN):
    status, _, text = lab.request("PUT", f"/machines/{machine_id}/settings", body, cookie=cookie, origin=origin)
    return status, lab.detail(text)


def add_machines() -> None:
    for machine_id, machine_type, state in (
        ("sim_conveyor_1", "conveyor", "eco_sleep"),
        ("sim_furnace_1", "furnace", "baking"),
        ("sim_hydraulic_press_1", "hydraulic_press", "idle"),
        ("sim_water_pump_1", "water_pump", "running"),
    ):
        remember_machine(machine_id, machine_type)
        live.latest_status[machine_id] = {"machine_id": machine_id, "machine_type": machine_type,
                                          "state": state, "is_estop_pressed": False}


def t01() -> None:
    global MANAGER
    title("T01", "Login authentication")
    ok_status, MANAGER, _ = lab.login("manager", "Manager-Pass-2026")
    got(f"right password: {ok_status}")
    wrong, _, wrong_text = lab.login("manager", "wrong-password")
    got(f"wrong password: {wrong} {lab.detail(wrong_text)}")
    unknown, _, unknown_text = lab.login("nobody", "wrong-password")
    got(f"unknown username: {unknown} {lab.detail(unknown_text)}")
    codes = []
    for attempt in range(1, 7):
        code, _, text = lab.login("operator", f"guess{attempt}", pc="10.0.0.71")
        codes.append(code)
    got(f"6 wrong tries from PC 10.0.0.71: {' '.join(map(str, codes))}, {lab.detail(text)}")
    outcome("T01", [
        expect(ok_status == 200, "the right password is accepted"),
        expect(wrong == 401 and unknown == 401, "a wrong password and an unknown username are refused"),
        expect(lab.detail(wrong_text) == lab.detail(unknown_text), "same message, so nobody learns if a username exists"),
        expect(codes[:5] == [401] * 5 and codes[5] == 429, "try 6 is locked out"),
    ])


def t02() -> None:
    title("T02", "Role based access control")
    _, operator, _ = lab.login("operator", "Operator-Pass-2026", pc="10.0.0.21")
    view, _, _ = lab.request("GET", "/machines", cookie=operator, pc="10.0.0.21")
    change, change_text = settings("sim_conveyor_1", {"max_starts_per_hour": 5}, operator)
    audit, _, audit_text = lab.request("GET", "/audit-log", cookie=operator, pc="10.0.0.21")
    got(f"operator views the machines: {view}")
    got(f"operator changes a machine setting: {change} {change_text}")
    got(f"operator opens the audit log: {audit} {lab.detail(audit_text)}")
    manager_audit, _, _ = lab.request("GET", "/audit-log", cookie=MANAGER)
    manager_change, _ = settings("sim_conveyor_1", {"max_starts_per_hour": 6}, MANAGER)
    got(f"manager opens the audit log: {manager_audit}, manager changes a setting: {manager_change}")
    outcome("T02", [
        expect(view == 200, "an operator can view the machines"),
        expect(change == 403 and audit == 403, "an operator can not change settings or open the audit log"),
        expect(manager_audit == 200 and manager_change == 200, "a manager can do both"),
    ])


def t03() -> None:
    title("T03", "Session and token security")
    _, headers, _ = lab.request("POST", "/login", {"username": "manager", "password": "Manager-Pass-2026"}, pc="10.0.0.22")
    cookie_header = next(value for value in headers.get_all("Set-Cookie") if value.startswith("access_token="))
    flags = [part.strip() for part in cookie_header.split(";")[1:]
             if not part.strip().lower().startswith(("max-age", "expires", "path"))]
    got(f"cookie flags: {', '.join(flags)}")
    token = lab.cookie_from(headers)
    claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    hours = (claims["exp"] - claims["iat"]) / 3600
    got(f"token: iss {claims['iss']}, aud {claims['aud']}, valid {hours:.0f} hours, own session id: {'jti' in claims}")
    lab.request("POST", "/logout", cookie=token, pc="10.0.0.22")
    reuse, _, reuse_text = lab.request("GET", "/me", cookie=token, pc="10.0.0.22")
    got(f"same cookie after log out: {reuse} {lab.detail(reuse_text)}")
    add_user("shift_lead", password_hash.hash("Shift-Lead-Pass-2026"), "manager")
    _, lead, _ = lab.login("shift_lead", "Shift-Lead-Pass-2026", pc="10.0.0.23")
    db.execute("UPDATE users SET role = 'operator' WHERE username = 'shift_lead'")
    db.commit()
    after, _, _ = lab.request("GET", "/audit-log", cookie=lead, pc="10.0.0.23")
    got(f"manager made operator, the old cookie opens the audit log: {after}")
    lowered = [flag.lower() for flag in flags]
    outcome("T03", [
        expect({"httponly", "secure", "samesite=strict"} <= set(lowered), "cookie is Secure, HttpOnly and SameSite=Strict"),
        expect(claims["iss"] == "green-factory" and claims["aud"] == "green-factory-dashboard" and "jti" in claims,
               "token has issuer, audience, expiry and a session id"),
        expect(reuse == 401, "a cookie is dead after log out"),
        expect(after == 403, "a role change counts right away"),
    ], "a demoted manager keeps the old rights until the token ends (8 h)")


def t06() -> None:
    title("T06", "Invalid sensor measurements")
    cases = [
        ("valid conveyor message", message("sim_conveyor_1", "conveyor", "active"), None, True),
        ("power_w is text", message("sim_conveyor_1", "conveyor", "active", power_w="abc"), None, False),
        ("power_w 99999 W, far above the maximum", message("sim_conveyor_1", "conveyor", "active", power_w=99999.0),
         None, False),
        ("machine_id does not match the topic", message("sim_conveyor_1", "conveyor", "active"), "sim_conveyor_2", False),
        ("press without oil temperature", message("sim_hydraulic_press_1", "hydraulic_press", "pressing",
                                                   pressure_bar=200.0, oil_level_pct=80.0), None, False),
    ]
    oks = []
    for text, data, topic_id, should_pass in cases:
        status, reason = read(data, topic_id)
        got(f"{text}: {'accepted' if status else 'skipped, ' + reason}")
        oks.append((status is not None) == should_pass)
    summary = data_quality.summary()
    got(f"data quality report: {summary['skipped']} skipped, reasons: {', '.join(summary['problems'])}")
    outcome("T06", [expect(all(oks), "only the valid message is accepted, the rest is skipped and counted")])


def t07() -> None:
    title("T07", "Timestamp and replay validation")
    skipped_before = data_quality.summary()["skipped"]
    first, _ = read(message("sim_furnace_1", "furnace", "baking", zone_temps_c=[190.0], setpoint_c=190.0))
    new = first is not None and not is_repeat(first)
    step_energy_wh(first)
    again, _ = read(message("sim_furnace_1", "furnace", "baking", ts=first.ts, zone_temps_c=[190.0], setpoint_c=190.0))
    repeat = again is not None and is_repeat(again)
    future, future_reason = read(message("sim_furnace_1", "furnace", "baking", ts=now(3600)))
    old, old_reason = read(message("sim_furnace_1", "furnace", "baking", ts=now(-86400)))
    got(f"new message: {'accepted' if new else 'skipped'}")
    got(f"same message again: {'seen as a repeat' if repeat else 'accepted again'}")
    got(f"time 1 hour in the future: {'accepted' if future else 'skipped, ' + future_reason}")
    got(f"time 1 day old: {'accepted' if old else 'skipped, ' + old_reason}")
    counted = data_quality.summary()["skipped"] - skipped_before
    got(f"skipped messages counted in the data quality report: {counted}")
    outcome("T07", [
        expect(new, "a new message is accepted"),
        expect(repeat, "the same message twice is a repeat and not saved again"),
        expect(future is None and old is None, "too far in the future or too old is skipped"),
        expect(counted == 2, "the skipped messages are counted"),
    ])


def t08() -> None:
    title("T08", "Machine sleep restrictions")
    press = "sim_hydraulic_press_1"
    defaults = get_machine_settings(press, "hydraulic_press")
    got(f"press defaults: allow_sleep {defaults['allow_sleep']}, max_starts_per_hour {defaults['max_starts_per_hour']}")
    disabled = command(press, "sleep", MANAGER)
    got(f"sleep while sleep is off: {disabled[0]} {disabled[1][:60]}")
    settings(press, {"allow_sleep": 1}, MANAGER)
    live.latest_status[press]["state"] = "pressing"
    pressing = command(press, "sleep", MANAGER)
    got(f"sleep allowed, but the press is pressing: {pressing[0]} {pressing[1]}")
    live.latest_status[press]["state"] = "idle"
    for start in range(10):
        for minutes, state in ((50 - start * 4, "eco_sleep"), (48 - start * 4, "idle")):
            db.execute(
                "INSERT INTO readings (machine_id, ts, state, power_w, voltage_v, current_a, step_energy_wh,"
                " is_product_detected, is_estop_pressed) VALUES (?, ?, ?, 0, 400, 0, 0, 0, 0)",
                (press, now(-minutes * 60).isoformat(), state),
            )
    db.commit()
    limit = command(press, "sleep", MANAGER)
    got(f"after 10 starts in the last hour: {limit[0]} {limit[1]}")
    db.execute("DELETE FROM readings WHERE machine_id = ?", (press,))
    db.commit()
    free = command(press, "sleep", MANAGER)
    got(f"idle, sleep allowed, no starts used: {free[0]} {free[1]}")
    got("503 means every check passed and only the missing Mosquitto stopped it")
    _, _, log_text = lab.request("GET", "/audit-log", cookie=MANAGER)
    blocked = [row for row in json.loads(log_text) if row["machine_id"] == press and row["result"].startswith("Blocked")]
    got(f"refused commands in the audit log: {len(blocked)}, for example: {blocked[-1]['result'] if blocked else 'none'}")
    outcome("T08", [
        expect(defaults["allow_sleep"] == 0 and disabled[0] == 409, "sleep is off by default"),
        expect(pressing[0] == 409, "no sleep during a press cycle"),
        expect(defaults["max_starts_per_hour"] == 10 and limit[0] == 409, "the limit of 10 starts per hour holds"),
        expect(free[0] == 503, "with every condition met the command goes through"),
        expect(len(blocked) == 3, "the 3 refused commands are in the audit log"),
    ])


def t09() -> None:
    title("T09", "Wake authorization")
    outside = "203.0.113.50"
    _, operator, _ = lab.login("operator", "Operator-Pass-2026", pc=outside)
    wake = command("sim_conveyor_1", "wake", operator, pc=outside)
    got(f"operator wakes sim_conveyor_1 from {outside} (outside): {wake[0]} {wake[1]}")
    got("503 means every check passed and only the missing Mosquitto stopped it")
    outcome("T09", [expect(wake[0] in (401, 403), "a wake from outside the factory network is refused")],
            "no network check for wake in the backend, removed on 2/12")


def t10() -> None:
    title("T10", "Machine settings and audit log")
    pump = "sim_water_pump_1"
    good = settings(pump, {"min_flow_l_min": 25}, MANAGER)
    high = settings(pump, {"min_flow_l_min": 5000}, MANAGER)
    low = settings(pump, {"min_flow_l_min": 0}, MANAGER)
    got(f"min_flow_l_min 25: {good[0]}, 5000: {high[0]}, 0: {low[0]}")
    _, _, text = lab.request("GET", "/audit-log", cookie=MANAGER)
    entries = json.loads(text)
    entries = entries.get("entries", entries) if isinstance(entries, dict) else entries
    entry = next((row for row in entries if str(row.get("action", "")).startswith("change min_flow_l_min to 25")), None)
    if entry:
        got(f"audit log: {entry['ts'][:19]} {entry['username']} {entry['machine_id']} {entry['action']} {entry['result']}")
    outcome("T10", [
        expect(good[0] == 200, "a value inside the limits is saved"),
        expect(high[0] == 422 and low[0] == 422, "values above and below the limits are refused"),
        expect(entry is not None and entry["username"] == "manager", "the change is in the audit log with user and time"),
    ])


def t11() -> None:
    title("T11", "Dashboard and origin protection")
    pump = "sim_water_pump_1"
    evil = settings(pump, {"dry_run_after_s": 10}, MANAGER, origin="https://evil.example")
    nobody = settings(pump, {"dry_run_after_s": 10}, None)
    good = settings(pump, {"dry_run_after_s": 10}, MANAGER)
    got(f"from https://evil.example with the manager cookie: {evil[0]} {evil[1]}")
    got(f"without logging in: {nobody[0]} {nobody[1]}")
    got(f"from the dashboard itself as manager: {good[0]}")
    outcome("T11", [
        expect(evil[0] == 403, "another website can not use the session"),
        expect(nobody[0] == 401, "no log in, no change"),
        expect(good[0] == 200, "the dashboard itself works"),
    ])


def t12() -> None:
    title("T12", "Health endpoint information")
    status, _, text = lab.request("GET", "/health", pc="10.0.0.99")
    got(f"/health without logging in: {status} {text}")
    body = json.loads(text)
    outcome("T12", [expect(set(body) == {"status"} and body["status"] in ("ok", "problem"),
                           "only ok or problem, no paths, settings or errors")])


def t13() -> None:
    title("T13", "Missing sensor data and alerts")
    conveyor = "sim_conveyor_1"
    live.last_received[conveyor] = now(-10)
    with contextlib.suppress(asyncio.TimeoutError), contextlib.redirect_stdout(io.StringIO()):
        asyncio.run(asyncio.wait_for(live.watch_for_offline(), 1.5))
    open_types = {(row["machine_id"], row["type"]) for row in alerts.list_alerts(open_only=True)}
    offline = (conveyor, "offline") in open_types
    got(f"{conveyor} sends nothing for 10 s: {'offline alert' if offline else 'no alert'}")

    furnace = "sim_furnace_1"
    furnace_settings = get_machine_settings(furnace, "furnace")
    hot, _ = read(message(furnace, "furnace", "baking", zone_temps_c=[150.0], setpoint_c=190.0))
    with contextlib.redirect_stdout(io.StringIO()):
        alerts.check_status(hot, furnace_settings)
    too_far = (furnace, "temperature") in {(r["machine_id"], r["type"]) for r in alerts.list_alerts(open_only=True)}
    got(f"furnace baking at 150 C, setpoint 190 C: {'temperature alert' if too_far else 'no alert'}")
    normal, _ = read(message(furnace, "furnace", "baking", zone_temps_c=[190.0], setpoint_c=190.0))
    with contextlib.redirect_stdout(io.StringIO()):
        alerts.check_status(normal, furnace_settings)
    missing, _ = read(message(furnace, "furnace", "baking"))
    if missing:
        with contextlib.redirect_stdout(io.StringIO()):
            alerts.check_status(missing, furnace_settings)
    missing_alert = any(r["machine_id"] == furnace and "no temperature" in r["message"]
                        for r in alerts.list_alerts(open_only=True))
    got(f"furnace baking without temperatures: {'accepted' if missing else 'skipped'}, "
        f"{'alert, no temperature while heating' if missing_alert else 'no alert'}")

    pump = "sim_water_pump_1"
    pump_settings = get_machine_settings(pump, "water_pump")
    start = now(-12)
    seen = []
    for seconds in (0, 5, 11):
        status, _ = read(message(pump, "water_pump", "running", ts=start + timedelta(seconds=seconds),
                                 flow_l_min=5.0, pressure_bar=3.0))
        with contextlib.redirect_stdout(io.StringIO()):
            alerts.check_status(status, pump_settings)
        dry = (pump, "pump_dry_run") in {(r["machine_id"], r["type"]) for r in alerts.list_alerts(open_only=True)}
        seen.append(dry)
        got(f"pump flow 5 L/min for {seconds} s (limit {pump_settings['min_flow_l_min']:.0f} L/min, "
            f"after {pump_settings['dry_run_after_s']} s): {'dry run alert' if dry else 'no alert yet'}")
    outcome("T13", [
        expect(offline, "a machine that stops sending gets an offline alert"),
        expect(too_far, "a furnace far from its setpoint gets a temperature alert"),
        expect(missing is None or missing_alert, "a baking furnace without temperatures is not seen as healthy"),
        expect(seen == [False, False, True], "dry run only after the low flow lasts long enough"),
    ], "a baking furnace without temperatures gets no alert")


def main_run() -> None:
    print(f"{B}GreenFactory verification tests T01 to T13{E}")
    print(f"{GR}Real backend code from this repo on 127.0.0.1:{lab.PORT}, with a temporary database.")
    print(f"T04 and T05 need the real Mosquitto and run on the Pi with pi_security_tests.sh.{E}")
    lab.start_backend()
    add_machines()
    for test in (t01, t02, t03, t06, t07, t08, t09, t10, t11, t12, t13):
        test()
    print(f"\n{B}Summary{E}")
    for code, word in results:
        colour = G if word == "PASS" else Y if word == "PARTLY" else R
        print(f"    {code}  {colour}{word}{E}")
    passed = sum(1 for _, word in results if word == "PASS")
    print(f"{B}{passed} of {len(results)} tests passed here, T04 and T05 on the Pi{E}")


if __name__ == "__main__":
    main_run()
