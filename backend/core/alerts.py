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
dry_run_since: dict[str, datetime] = {}
sends_temperatures: set[str] = set()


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
    elif status.machine_type == "hydraulic_press":
        check_hydraulic_press(status, machine_settings)
    elif status.machine_type == "water_pump":
        check_water_pump(status, machine_settings)


def check_temperature(status: StatusMessage, margin_c: float) -> None:
    if status.zone_temps_c is not None:
        sends_temperatures.add(status.machine_id)
    elif status.state in TEMPERATURE_CHECK_STATES and status.machine_id in sends_temperatures:
        open_alert(status.machine_id, "temperature", "The furnace sends no temperature while it is heating")
        return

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


# These thresholds are deliberately configurable placeholders, not certified safety limits.
def check_hydraulic_press(status: StatusMessage, settings: dict[str, float]) -> None:
    if status.state == "eco_sleep":
        for alert_type in ("press_pressure", "oil_temperature", "oil_level"):
            solve_alert(status.machine_id, alert_type)
        return
    if status.pressure_bar is not None and status.pressure_bar > settings["pressure_alarm_bar"]:
        open_alert(status.machine_id, "press_pressure",
                   f"Hydraulic pressure is {status.pressure_bar:.1f} bar; configured alert is {settings['pressure_alarm_bar']:.1f} bar")
    else:
        solve_alert(status.machine_id, "press_pressure")
    if status.oil_temp_c is not None and status.oil_temp_c > settings["oil_temp_alarm_c"]:
        open_alert(status.machine_id, "oil_temperature",
                   f"Hydraulic oil temperature is {status.oil_temp_c:.1f} °C")
    else:
        solve_alert(status.machine_id, "oil_temperature")
    if status.oil_level_pct is not None and status.oil_level_pct < settings["oil_level_min_pct"]:
        open_alert(status.machine_id, "oil_level",
                   f"Hydraulic oil level is {status.oil_level_pct:.1f}%")
    else:
        solve_alert(status.machine_id, "oil_level")


def check_water_pump(status: StatusMessage, settings: dict[str, float]) -> None:
    if status.state == "eco_sleep":
        for alert_type in ("pump_dry_run", "pump_pressure", "pump_vibration"):
            solve_alert(status.machine_id, alert_type)
        dry_run_since.pop(status.machine_id, None)
        return

    if status.state == "running" and status.flow_l_min is not None:
        if status.flow_l_min < settings["min_flow_l_min"]:
            since = dry_run_since.setdefault(status.machine_id, status.ts)
            elapsed = (status.ts - since).total_seconds()
            if elapsed >= settings["dry_run_after_s"]:
                open_alert(status.machine_id, "pump_dry_run",
                           f"Pump flow stayed below {settings['min_flow_l_min']:.1f} L/min for {elapsed:.0f} s")
        else:
            dry_run_since.pop(status.machine_id, None)
            solve_alert(status.machine_id, "pump_dry_run")
    else:
        dry_run_since.pop(status.machine_id, None)
        solve_alert(status.machine_id, "pump_dry_run")

    if status.pressure_bar is not None and status.state == "running":
        if status.pressure_bar > settings["max_pressure_bar"]:
            open_alert(status.machine_id, "pump_pressure",
                       f"Discharge pressure is {status.pressure_bar:.1f} bar; configured maximum is {settings['max_pressure_bar']:.1f} bar")
        elif status.pressure_bar < settings["min_pressure_bar"]:
            open_alert(status.machine_id, "pump_pressure",
                       f"Discharge pressure is {status.pressure_bar:.1f} bar; configured minimum is {settings['min_pressure_bar']:.1f} bar")
        else:
            solve_alert(status.machine_id, "pump_pressure")
    else:
        solve_alert(status.machine_id, "pump_pressure")

    # Missing optional vibration is unknown, not a healthy reading: leave any existing alert untouched.
    if status.vibration_mm_s is not None:
        if status.vibration_mm_s > settings["vibration_alarm_mm_s"]:
            open_alert(status.machine_id, "pump_vibration",
                       f"Pump vibration is {status.vibration_mm_s:.1f} mm/s")
        else:
            solve_alert(status.machine_id, "pump_vibration")
