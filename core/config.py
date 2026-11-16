from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATABASE_FILE = PROJECT_DIR / "greenfactory.db"
SCHEMA_FILE = PROJECT_DIR / "schema.sql"
STATIC_DIR = PROJECT_DIR / "static"

MQTT_HOST = "localhost"
MQTT_USERNAME = "fastapi"

# Timing
MAX_GAP_S = 5
OFFLINE_AFTER_S = 5
CONFIRM_AFTER_S = 5

# Log in
LOGIN_HOURS = 8
LOGIN_MAX_FAILS = 5
LOGIN_LOCK_S = 300

# Database cleanup: per second data is kept this long, after that only per minute
KEEP_PER_SECOND_DAYS = 7
CLEANUP_HOUR = 3

# Used until a manager changes them on the settings page
DEFAULT_SETTINGS = {
    "price_eur_per_kwh": 0.18,
    "co2_kg_per_kwh": 0.20,
}
DEFAULT_MACHINE_SETTINGS = {
    "conveyor": {
        "idle_after_s": 10,
        "sleep_after_s": 30,
        "max_starts_per_hour": 6,
        "jam_after_s": 10,
    },
    "furnace": {
        "standby_after_s": 900,
        "standby_temp_c": 120,
        "temp_alarm_margin_c": 10,
    },
}

# Machine states
IDLE_STATES = {"idle", "hot_idle"}
SLEEP_STATES = {"eco_sleep", "standby"}
TEMPERATURE_CHECK_STATES = {"baking", "hot_idle"}
