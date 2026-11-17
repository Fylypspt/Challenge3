from datetime import datetime

from fastapi.sse import ServerSentEvent

from core.broadcast import send_to_dashboards
from core.config import TEMPERATURE_CHECK_STATES
from core.database import db, utc_now_iso
from core.models import StatusMessage

# (machine_id, alert type) -> id of the open alert in the database
open_alerts: dict[tuple[str, str], int] = {}
# When the product sensor of a conveyor started being blocked
blocked_since: dict[str, datetime] = {}


def load_open_alerts() -> None:
    open_alerts.clear()
    for row in db.execute("SELECT id, machine_id, type FROM alerts WHERE solved_at IS NULL"):
        open_alerts[(row["machine_id"], row["type"])] = row["id"]


def alert_by_id(alert_id: int) -> dict:
    return dict(db.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone())


def list_alerts(open_only: bool = False, limit: int = 200) -> list[dict]:
    rows = db.execute(
        """
        SELECT * FROM alerts
        WHERE solved_at IS NULL OR ? = 0
        ORDER BY id DESC
        LIMIT ?
        """,
        (open_only, limit),
    )
    return [dict(row) for row in rows]


def alert_event(alert: dict) -> ServerSentEvent:
    return ServerSentEvent(event="alert", data=alert)


def open_alert(machine_id: str, alert_type: str, message: str) -> None:
    key = (machine_id, alert_type)
    if key in open_alerts:
        return
    cursor = db.execute(
        "INSERT INTO alerts (machine_id, type, message, started_at) VALUES (?, ?, ?, ?)",
        (machine_id, alert_type, message, utc_now_iso()),
    )
    db.commit()
    open_alerts[key] = cursor.lastrowid
    send_to_dashboards(alert_event(alert_by_id(cursor.lastrowid)))
    print(f"Alert: {machine_id}, {message}")


def solve_alert(machine_id: str, alert_type: str) -> None:
    alert_id = open_alerts.pop((machine_id, alert_type), None)
    if alert_id is None:
        return
    db.execute("UPDATE alerts SET solved_at = ? WHERE id = ?", (utc_now_iso(), alert_id))
    db.commit()
    send_to_dashboards(alert_event(alert_by_id(alert_id)))


def check_status(status: StatusMessage, machine_settings: dict[str, float]) -> None:
    if status.is_estop_pressed:
        open_alert(status.machine_id, "estop", "The emergency stop is pressed")
    else:
        solve_alert(status.machine_id, "estop")

    if status.machine_type == "furnace":
        check_temperature(status, machine_settings["temp_alarm_margin_c"])
    if status.machine_type == "conveyor":
        check_jam(status, machine_settings["jam_after_s"])


def check_temperature(status: StatusMessage, margin_c: float) -> None:
    can_check = (
        status.state in TEMPERATURE_CHECK_STATES
        and status.zone_temps_c is not None
        and status.setpoint_c is not None
    )
    if not can_check:
        solve_alert(status.machine_id, "temperature")
        return

    too_far = [
        (zone, temp_c)
        for zone, temp_c in enumerate(status.zone_temps_c, start=1)
        if abs(temp_c - status.setpoint_c) > margin_c
    ]
    if too_far:
        zone, temp_c = too_far[0]
        open_alert(
            status.machine_id,
            "temperature",
            f"Zone {zone} is {temp_c:.1f} °C, the setpoint is {status.setpoint_c:.1f} °C",
        )
    else:
        solve_alert(status.machine_id, "temperature")


def check_jam(status: StatusMessage, jam_after_s: float) -> None:
    # A product that blocks the sensor for too long while the belt runs is stuck
    if status.is_product_detected and status.state == "active":
        since = blocked_since.setdefault(status.machine_id, status.ts)
        blocked_s = (status.ts - since).total_seconds()
        if blocked_s >= jam_after_s:
            open_alert(status.machine_id, "jam", f"A product has blocked the sensor for {blocked_s:.0f} s")
    else:
        blocked_since.pop(status.machine_id, None)
        solve_alert(status.machine_id, "jam")
