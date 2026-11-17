import sqlite3
from datetime import datetime, timezone

from core.config import DATABASE_FILE, SCHEMA_FILE
from core.models import StatusMessage

db = sqlite3.connect(DATABASE_FILE, check_same_thread=False)
db.row_factory = sqlite3.Row


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_tables() -> None:
    db.executescript(SCHEMA_FILE.read_text())


# Machines

def remember_machine(machine_id: str, machine_type: str) -> bool:
    """Save a machine the first time it sends something. True when it's new."""
    cursor = db.execute(
        "INSERT OR IGNORE INTO machines (machine_id, machine_type, first_seen) VALUES (?, ?, ?)",
        (machine_id, machine_type, utc_now_iso()),
    )
    db.commit()
    return cursor.rowcount == 1


def all_machines() -> list[dict]:
    rows = db.execute("SELECT machine_id, machine_type FROM machines ORDER BY machine_id").fetchall()
    return [dict(row) for row in rows]


def machine_type_of(machine_id: str) -> str | None:
    row = db.execute("SELECT machine_type FROM machines WHERE machine_id = ?", (machine_id,)).fetchone()
    return row["machine_type"] if row else None


# Readings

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


# Users

def find_user(username: str) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


def add_user(username: str, password_hash: str, role: str) -> None:
    db.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
        (username, password_hash, role),
    )
    db.commit()


# Audit log

def write_audit_log(username: str, machine_id: str, action: str, result: str) -> int:
    cursor = db.execute(
        "INSERT INTO audit_log (ts, username, machine_id, action, result) VALUES (?, ?, ?, ?, ?)",
        (utc_now_iso(), username, machine_id, action, result),
    )
    db.commit()
    return cursor.lastrowid


def update_audit_result(audit_id: int, result: str) -> None:
    db.execute("UPDATE audit_log SET result = ? WHERE id = ?", (result, audit_id))
    db.commit()


def audit_log_entries(limit: int = 100) -> list[dict]:
    rows = db.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]
