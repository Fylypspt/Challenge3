import sqlite3

from core.config import DEFAULT_MACHINE_SETTINGS, DEFAULT_SETTINGS
from core.database import db, utc_now_iso

_settings_cache: dict[str, float] | None = None
_machine_cache: dict[str, dict[str, float]] = {}


def whole_if_possible(value: float) -> int | float:
    # SQLite saves every setting as a decimal number, but 15 s should stay 15, not 15.0
    return int(value) if float(value).is_integer() else value


def get_settings() -> dict[str, float]:
    global _settings_cache
    if _settings_cache is None:
        values = dict(DEFAULT_SETTINGS)
        for row in db.execute("SELECT name, value FROM settings"):
            values[row["name"]] = row["value"]
        _settings_cache = values
    return dict(_settings_cache)


def save_settings(changes: dict[str, float]) -> None:
    global _settings_cache
    valid_from = utc_now_iso()
    with db:
        db.executemany(
            """
            INSERT INTO settings (name, value) VALUES (?, ?)
            ON CONFLICT (name) DO UPDATE SET value = excluded.value
            """,
            changes.items(),
        )
        db.executemany(
            "INSERT OR REPLACE INTO settings_history (name, value, valid_from) VALUES (?, ?, ?)",
            [(name, value, valid_from) for name, value in changes.items()],
        )
    _settings_cache = None


def settings_periods(
    start: str, end: str, connection: sqlite3.Connection = db
) -> list[tuple[str, str, dict[str, float]]]:
    """Splits start to end into parts in which the price and the CO2 factor stayed the same.
    Each part is (start, end, settings of that time)."""
    values = dict(DEFAULT_SETTINGS)
    changes = []
    rows = connection.execute(
        "SELECT name, value, valid_from FROM settings_history WHERE valid_from < ? ORDER BY valid_from",
        (end,),
    )
    for row in rows:
        if row["valid_from"] <= start:
            values[row["name"]] = row["value"]
        else:
            changes.append(row)

    periods = []
    period_start = start
    for row in changes:
        if row["valid_from"] != period_start:
            periods.append((period_start, row["valid_from"], dict(values)))
            period_start = row["valid_from"]
        values[row["name"]] = row["value"]
    periods.append((period_start, end, dict(values)))
    return periods


def allowed_machine_settings(machine_type: str) -> set[str]:
    return set(DEFAULT_MACHINE_SETTINGS.get(machine_type, {}))


def get_machine_settings(machine_id: str, machine_type: str) -> dict[str, float]:
    if machine_id not in _machine_cache:
        values = dict(DEFAULT_MACHINE_SETTINGS.get(machine_type, {}))
        rows = db.execute(
            "SELECT name, value FROM machine_settings WHERE machine_id = ?", (machine_id,)
        )
        for row in rows:
            if row["name"] in values:
                values[row["name"]] = whole_if_possible(row["value"])
        _machine_cache[machine_id] = values
    return dict(_machine_cache[machine_id])


def save_machine_settings(machine_id: str, changes: dict[str, float]) -> None:
    with db:
        db.executemany(
            """
            INSERT INTO machine_settings (machine_id, name, value) VALUES (?, ?, ?)
            ON CONFLICT (machine_id, name) DO UPDATE SET value = excluded.value
            """,
            [(machine_id, name, value) for name, value in changes.items()],
        )
    _machine_cache.pop(machine_id, None)
