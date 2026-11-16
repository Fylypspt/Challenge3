import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone

from core.config import CLEANUP_HOUR, KEEP_PER_SECOND_DAYS
from core.database import db


def clean_up_old_readings() -> int:
    """Turn per second rows older than KEEP_PER_SECOND_DAYS into one row per minute per state."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_PER_SECOND_DAYS)
    cutoff = cutoff.replace(second=0, microsecond=0).isoformat()
    with db:
        db.execute(
            """
            WITH flagged AS (
                SELECT machine_id, ts, state, power_w, step_energy_wh,
                       CASE WHEN is_product_detected = 1
                             AND COALESCE(LAG(is_product_detected) OVER per_machine, 0) = 0
                            THEN 1 ELSE 0 END AS new_product,
                       CASE WHEN LAG(state) OVER per_machine = 'eco_sleep' AND state <> 'eco_sleep'
                            THEN 1 ELSE 0 END AS new_start
                FROM readings
                WHERE ts < :cutoff
                WINDOW per_machine AS (PARTITION BY machine_id ORDER BY ts)
            )
            INSERT INTO readings_minute (machine_id, minute_start, state, avg_power_w, seconds,
                                         energy_wh, product_count, start_count)
            SELECT machine_id, substr(ts, 1, 16) || ':00+00:00', state, AVG(power_w), COUNT(*),
                   SUM(step_energy_wh), SUM(new_product), SUM(new_start)
            FROM flagged
            GROUP BY machine_id, substr(ts, 1, 16), state
            """,
            {"cutoff": cutoff},
        )
        removed = db.execute("DELETE FROM readings WHERE ts < ?", (cutoff,)).rowcount
    return removed


def seconds_until_next_cleanup() -> float:
    now = datetime.now().astimezone()
    next_run = now.replace(hour=CLEANUP_HOUR, minute=0, second=0, microsecond=0)
    if next_run <= now:
        next_run += timedelta(days=1)
    return (next_run - now).total_seconds()


async def clean_up_every_night() -> None:
    while True:
        try:
            removed = clean_up_old_readings()
            if removed:
                print(f"Cleanup: {removed} old rows turned into per minute rows")
        except sqlite3.Error as error:
            print(f"Cleanup failed: {error}")
        await asyncio.sleep(seconds_until_next_cleanup())
