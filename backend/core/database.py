import sqlite3
from datetime import datetime, timezone

from core.config import DATABASE_FILE, DEFAULT_SETTINGS, SCHEMA_FILE
from core.models import StatusMessage

db = sqlite3.connect(DATABASE_FILE, check_same_thread=False)
db.row_factory = sqlite3.Row

# Used for the price history of a database that existed before settings_history: the current
# price counts for all the data that is already there
BEGINNING_OF_TIME = "0001-01-01T00:00:00+00:00"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def open_read_connection() -> sqlite3.Connection:
    """A separate read-only connection, for slow reports that run in their own thread."""
    connection = sqlite3.connect(f"file:{DATABASE_FILE}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def create_tables(connection: sqlite3.Connection = db) -> None:
    connection.executescript(SCHEMA_FILE.read_text())
    migrate_machine_extensions(connection)
    start_settings_history(connection)



def migrate_machine_extensions(connection: sqlite3.Connection) -> None:
    """Add process columns and widen machine/alert CHECK constraints on existing installations."""
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(readings)")}
    for name in ("pressure_bar", "oil_temp_c", "oil_level_pct", "flow_l_min", "vibration_mm_s"):
        if name not in columns:
            connection.execute(f"ALTER TABLE readings ADD COLUMN {name} REAL")

    machine_sql = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='machines'"
    ).fetchone()[0]
    if "hydraulic_press" not in machine_sql:
        connection.executescript("""
            ALTER TABLE machines RENAME TO machines_old;
            CREATE TABLE machines (
                machine_id TEXT PRIMARY KEY,
                machine_type TEXT NOT NULL CHECK (machine_type IN ('conveyor','furnace','hydraulic_press','water_pump')),
                first_seen TEXT NOT NULL
            );
            INSERT INTO machines SELECT * FROM machines_old;
            DROP TABLE machines_old;
        """)

    alert_sql = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='alerts'"
    ).fetchone()[0]
    if "pump_dry_run" not in alert_sql:
        connection.executescript("""
            ALTER TABLE alerts RENAME TO alerts_old;
            CREATE TABLE alerts (
                id INTEGER PRIMARY KEY,
                machine_id TEXT NOT NULL,
                type TEXT NOT NULL CHECK (type IN (
                    'estop','temperature','offline','jam','press_pressure','oil_temperature',
                    'oil_level','pump_dry_run','pump_pressure','pump_vibration'
                )),
                message TEXT NOT NULL,
                started_at TEXT NOT NULL,
                solved_at TEXT
            );
            INSERT INTO alerts SELECT * FROM alerts_old;
            DROP TABLE alerts_old;
        """)
    connection.commit()

def start_settings_history(connection: sqlite3.Connection) -> None:
    with connection:
        for name, default in DEFAULT_SETTINGS.items():
            has_history = connection.execute(
                "SELECT 1 FROM settings_history WHERE name = ? LIMIT 1", (name,)
            ).fetchone()
            if has_history:
                continue
            row = connection.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()
            connection.execute(
                "INSERT INTO settings_history (name, value, valid_from) VALUES (?, ?, ?)",
                (name, row[0] if row else default, BEGINNING_OF_TIME),
            )


# Machines

def remember_machine(machine_id: str, machine_type: str) -> bool:
    """Save a machine the first time it sends something. True when it's new."""
    cursor = db.execute(
        "INSERT OR IGNORE INTO machines (machine_id, machine_type, first_seen) VALUES (?, ?, ?)",
        (machine_id, machine_type, utc_now_iso()),
    )
    db.commit()
    return cursor.rowcount == 1


def all_machines(connection: sqlite3.Connection = db) -> list[dict]:
    rows = connection.execute("SELECT machine_id, machine_type FROM machines ORDER BY machine_id").fetchall()
    return [dict(row) for row in rows]


def machine_type_of(machine_id: str) -> str | None:
    row = db.execute("SELECT machine_type FROM machines WHERE machine_id = ?", (machine_id,)).fetchone()
    return row["machine_type"] if row else None


# Readings

def save_reading(status: StatusMessage, step_wh: float) -> None:
    db.execute(
        """
        INSERT INTO readings (machine_id, ts, state, power_w, voltage_v, current_a,
                              step_energy_wh, is_product_detected, is_estop_pressed,
                              pressure_bar, oil_temp_c, oil_level_pct, flow_l_min, vibration_mm_s)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            status.pressure_bar,
            status.oil_temp_c,
            status.oil_level_pct,
            status.flow_l_min,
            status.vibration_mm_s,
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



def add_session(jti: str, username: str, expires_at: str) -> None:
    db.execute("DELETE FROM sessions WHERE expires_at < ?", (utc_now_iso(),))
    db.execute("INSERT INTO sessions (jti, username, expires_at) VALUES (?, ?, ?)", (jti, username, expires_at))
    db.commit()


def session_is_open(jti: str) -> bool:
    row = db.execute("SELECT 1 FROM sessions WHERE jti = ? AND expires_at > ?", (jti, utc_now_iso())).fetchone()
    return row is not None


def close_session(jti: str) -> None:
    db.execute("DELETE FROM sessions WHERE jti = ?", (jti,))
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
