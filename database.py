import sqlite3
from pathlib import Path

from config import CO2_KG_PER_KWH, PRICE_EUR_PER_KWH
from models import StatusMessage

PROJECT_DIR = Path(__file__).parent

db = sqlite3.connect(PROJECT_DIR / "greenfactory.db", check_same_thread=False)
db.row_factory = sqlite3.Row


def create_tables() -> None:
    db.executescript((PROJECT_DIR / "schema.sql").read_text())


def save_reading(status: StatusMessage, step_wh: float) -> None:
    db.execute(
        """
        INSERT INTO readings (machine_id, ts, state, power_w, voltage_v, current_a,
                              step_energy_wh, is_product_detected, is_estop_pressed)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            status.machine_id,
            status.ts.isoformat(),
            status.state,
            status.power_w,
            status.voltage_v,
            status.current_a,
            step_wh,
            status.is_product_detected,
            status.is_estop_pressed,
        ),
    )
    db.commit()


def today_totals() -> list[dict]:
    rows = db.execute(
        """
        SELECT machine_id,
               COUNT(*)                                        AS readings,
               ROUND(SUM(step_energy_wh), 4)                   AS energy_wh,
               ROUND(SUM(step_energy_wh) / 1000, 6)            AS energy_kwh,
               ROUND(SUM(step_energy_wh) / 1000 * ?, 6)        AS cost_eur,
               ROUND(SUM(step_energy_wh) / 1000 * ?, 6)        AS co2_kg,
               ROUND(SUM(CASE WHEN state IN ('idle', 'hot_idle')
                              THEN step_energy_wh ELSE 0 END) / 1000, 6) AS wasted_kwh
        FROM readings
        WHERE ts >= date('now')
        GROUP BY machine_id
        ORDER BY machine_id
        """,
        (PRICE_EUR_PER_KWH, CO2_KG_PER_KWH),
    ).fetchall()
    return [dict(row) for row in rows]
