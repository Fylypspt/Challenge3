import sqlite3
from datetime import date, datetime, time, timedelta, timezone

from core.config import IDLE_STATES, SLEEP_STATES
from core.database import all_machines, db
from core.settings import settings_periods

GROUP_FORMATS = {
    "hour": "%Y-%m-%d %H:00",
    "day": "%Y-%m-%d",
    "month": "%Y-%m",
}


def local_day_bounds(first_day: date, last_day: date | None = None) -> tuple[str, str]:
    """UTC start and end of one or more days in the Pi's own time zone (Dutch time)."""
    last_day = last_day or first_day
    start = datetime.combine(first_day, time.min).astimezone()
    end = datetime.combine(last_day + timedelta(days=1), time.min).astimezone()
    return start.astimezone(timezone.utc).isoformat(), end.astimezone(timezone.utc).isoformat()


def local_today() -> date:
    return datetime.now().astimezone().date()


def _weighted_power(rows: list, states: set[str]) -> tuple[float | None, float]:
    seconds = sum(row["seconds"] for row in rows if row["state"] in states)
    if seconds == 0:
        return None, 0
    power_seconds = sum(row["power_seconds"] for row in rows if row["state"] in states)
    return power_seconds / seconds, seconds


def _count_products_and_starts(
    machine_id: str, start: str, end: str, connection: sqlite3.Connection = db
) -> tuple[int, int]:
    raw = connection.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN is_product_detected = 1 AND COALESCE(previous_product, 0) = 0
                              THEN 1 ELSE 0 END), 0) AS products,
            COALESCE(SUM(CASE WHEN previous_state = 'eco_sleep' AND state <> 'eco_sleep'
                              THEN 1 ELSE 0 END), 0) AS starts
        FROM (
            SELECT is_product_detected, state,
                   LAG(is_product_detected) OVER (ORDER BY ts) AS previous_product,
                   LAG(state) OVER (ORDER BY ts) AS previous_state
            FROM readings
            WHERE machine_id = ? AND ts >= ? AND ts < ?
        )
        """,
        (machine_id, start, end),
    ).fetchone()
    old = connection.execute(
        """
        SELECT COALESCE(SUM(product_count), 0) AS products, COALESCE(SUM(start_count), 0) AS starts
        FROM readings_minute
        WHERE machine_id = ? AND minute_start >= ? AND minute_start < ?
        """,
        (machine_id, start, end),
    ).fetchone()
    return raw["products"] + old["products"], raw["starts"] + old["starts"]


def machine_summary(machine_id: str, start: str, end: str, connection: sqlite3.Connection = db) -> dict:
    # Cost and CO2 use the price and CO2 factor that were set at that time, not today's
    by_state: dict[str, dict] = {}
    cost_eur = co2_kg = 0.0
    for period_start, period_end, settings in settings_periods(start, end, connection):
        rows = connection.execute(
            """
            SELECT state,
                   SUM(seconds)            AS seconds,
                   SUM(energy_wh)          AS energy_wh,
                   SUM(power_w * seconds)  AS power_seconds
            FROM all_readings
            WHERE machine_id = ? AND ts >= ? AND ts < ?
            GROUP BY state
            """,
            (machine_id, period_start, period_end),
        )
        for row in rows:
            cost_eur += row["energy_wh"] / 1000 * settings["price_eur_per_kwh"]
            co2_kg += row["energy_wh"] / 1000 * settings["co2_kg_per_kwh"]
            total = by_state.setdefault(row["state"], {"state": row["state"], "seconds": 0, "energy_wh": 0.0, "power_seconds": 0.0})
            total["seconds"] += row["seconds"]
            total["energy_wh"] += row["energy_wh"]
            total["power_seconds"] += row["power_seconds"]
    rows = list(by_state.values())

    energy_wh = sum(row["energy_wh"] for row in rows)
    wasted_wh = sum(row["energy_wh"] for row in rows if row["state"] in IDLE_STATES)
    idle_power_w, _ = _weighted_power(rows, IDLE_STATES)
    sleep_power_w, sleep_time_s = _weighted_power(rows, SLEEP_STATES)

    saved_wh = 0.0
    if idle_power_w is not None and sleep_power_w is not None:
        saved_wh = max(0.0, idle_power_w - sleep_power_w) * sleep_time_s / 3600

    product_count, start_count = _count_products_and_starts(machine_id, start, end, connection)
    energy_kwh = energy_wh / 1000

    return {
        "machine_id": machine_id,
        "energy_wh": round(energy_wh, 4),
        "energy_kwh": round(energy_kwh, 6),
        "cost_eur": round(cost_eur, 6),
        "co2_kg": round(co2_kg, 6),
        "wasted_kwh": round(wasted_wh / 1000, 6),
        "saved_kwh": round(saved_wh / 1000, 6),
        "time_in_state_s": {row["state"]: row["seconds"] for row in rows},
        "product_count": product_count,
        "wh_per_product": round(energy_wh / product_count, 4) if product_count else None,
        "start_count": start_count,
    }


def today_totals() -> list[dict]:
    start, end = local_day_bounds(local_today())
    return [machine_summary(machine["machine_id"], start, end) for machine in all_machines()]


def live_products(machine_id: str) -> dict:
    one_minute_ago = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
    last_hour = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    rows = db.execute(
        """
        SELECT ts FROM (
            SELECT ts, is_product_detected,
                   LAG(is_product_detected) OVER (ORDER BY ts) AS previous_product
            FROM readings
            WHERE machine_id = ? AND ts >= ?
        )
        WHERE is_product_detected = 1 AND COALESCE(previous_product, 0) = 0
        ORDER BY ts
        """,
        (machine_id, last_hour),
    ).fetchall()
    product_times = [row["ts"] for row in rows]
    seconds_since = None
    if product_times:
        last = datetime.fromisoformat(product_times[-1])
        seconds_since = round((datetime.now(timezone.utc) - last).total_seconds())
    return {
        "products_per_min": sum(1 for ts in product_times if ts >= one_minute_ago),
        "seconds_since_product_s": seconds_since,
    }


def recent_readings(machine_id: str, minutes: int) -> list[dict]:
    since = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    rows = db.execute(
        """
        SELECT ts, state, power_w FROM readings
        WHERE machine_id = ? AND ts >= ?
        ORDER BY ts
        """,
        (machine_id, since),
    ).fetchall()
    return [dict(row) for row in rows]


def starts_in_last_hour(machine_id: str) -> int:
    """How often a machine woke up from eco sleep in the last 60 minutes."""
    now = datetime.now(timezone.utc)
    _, starts = _count_products_and_starts(machine_id, (now - timedelta(hours=1)).isoformat(), now.isoformat())
    return starts


def history(
    group: str, first_day: date, last_day: date, machine_id: str | None, connection: sqlite3.Connection = db
) -> list[dict]:
    start, end = local_day_bounds(first_day, last_day)
    # One query per part with the same price, so a new price doesn't change older costs
    rows = []
    for period_start, period_end, settings in settings_periods(start, end, connection):
        part = connection.execute(
            """
            SELECT strftime(?, ts, 'localtime') AS period,
                   machine_id,
                   state,
                   SUM(energy_wh)         AS energy_wh,
                   SUM(seconds)           AS seconds,
                   SUM(power_w * seconds) AS power_seconds
            FROM all_readings
            WHERE ts >= ? AND ts < ? AND (? IS NULL OR machine_id = ?)
            GROUP BY period, machine_id, state
            """,
            (GROUP_FORMATS[group], period_start, period_end, machine_id, machine_id),
        )
        rows.extend((row, settings) for row in part)

    # Saved energy = (idle power - sleep power) x time asleep. The idle and sleep power are the
    # averages of the whole range per machine, so hours, days and months add up to the same total.
    rows_per_machine: dict[str, list] = {}
    for row, _ in rows:
        rows_per_machine.setdefault(row["machine_id"], []).append(row)
    saved_w_per_machine = {}
    for machine, machine_rows in rows_per_machine.items():
        idle_power_w, _ = _weighted_power(machine_rows, IDLE_STATES)
        sleep_power_w, _ = _weighted_power(machine_rows, SLEEP_STATES)
        both_known = idle_power_w is not None and sleep_power_w is not None
        saved_w_per_machine[machine] = max(0.0, idle_power_w - sleep_power_w) if both_known else 0.0

    names = ["energy_wh", "wasted_wh", "saved_wh", "cost_eur", "co2_kg", "saved_eur", "saved_co2_kg"]
    totals: dict[tuple[str, str], dict] = {}
    for row, settings in rows:
        total = totals.setdefault((row["period"], row["machine_id"]), dict.fromkeys(names, 0.0))
        price, co2_factor = settings["price_eur_per_kwh"], settings["co2_kg_per_kwh"]
        total["energy_wh"] += row["energy_wh"]
        total["cost_eur"] += row["energy_wh"] / 1000 * price
        total["co2_kg"] += row["energy_wh"] / 1000 * co2_factor
        if row["state"] in IDLE_STATES:
            total["wasted_wh"] += row["energy_wh"]
        if row["state"] in SLEEP_STATES:
            saved_wh = saved_w_per_machine[row["machine_id"]] * row["seconds"] / 3600
            total["saved_wh"] += saved_wh
            total["saved_eur"] += saved_wh / 1000 * price
            total["saved_co2_kg"] += saved_wh / 1000 * co2_factor

    result = []
    for (period, machine), total in sorted(totals.items()):
        result.append(
            {
                "period": period,
                "machine_id": machine,
                "energy_kwh": round(total["energy_wh"] / 1000, 6),
                "cost_eur": round(total["cost_eur"], 6),
                "co2_kg": round(total["co2_kg"], 6),
                "wasted_kwh": round(total["wasted_wh"] / 1000, 6),
                "saved_kwh": round(total["saved_wh"] / 1000, 6),
                "saved_eur": round(total["saved_eur"], 6),
                "saved_co2_kg": round(total["saved_co2_kg"], 6),
            }
        )
    return result


def expected_savings(price_eur_per_kwh: float, connection: sqlite3.Connection = db) -> list[dict]:
    """Average saved energy of the last 7 full days, times 365. Uses today's price, it's a forecast."""
    today = local_today()
    results = []
    for machine in all_machines(connection):
        daily_saved = []
        for days_back in range(1, 8):
            start, end = local_day_bounds(today - timedelta(days=days_back))
            summary = machine_summary(machine["machine_id"], start, end, connection)
            if summary["energy_wh"] > 0:
                daily_saved.append(summary["saved_kwh"])
        per_day = sum(daily_saved) / len(daily_saved) if daily_saved else None
        per_year = per_day * 365 if per_day is not None else None
        results.append(
            {
                "machine_id": machine["machine_id"],
                "days_used": len(daily_saved),
                "saved_kwh_per_day": round(per_day, 6) if per_day is not None else None,
                "saved_kwh_per_year": round(per_year, 3) if per_year is not None else None,
                "savings_eur_per_year": (
                    round(per_year * price_eur_per_kwh, 2) if per_year is not None else None
                ),
            }
        )
    return results
