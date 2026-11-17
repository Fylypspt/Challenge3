from core.config import DEFAULT_MACHINE_SETTINGS, DEFAULT_SETTINGS
from core.database import db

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
    with db:
        db.executemany(
            """
            INSERT INTO settings (name, value) VALUES (?, ?)
            ON CONFLICT (name) DO UPDATE SET value = excluded.value
            """,
            changes.items(),
        )
    _settings_cache = None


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
