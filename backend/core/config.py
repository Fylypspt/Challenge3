from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATABASE_FILE = PROJECT_DIR / "greenfactory.db"
SCHEMA_FILE = PROJECT_DIR / "schema.sql"
# The built dashboard (npm run build in the dashboard folder)
DASHBOARD_DIR = PROJECT_DIR.parent / "dashboard" / "dist"

MQTT_HOST = "localhost"
MQTT_USERNAME = "fastapi"

# Timing
MAX_GAP_S = 5
OFFLINE_AFTER_S = 5
# After FastAPI starts, a machine that sends nothing for this long gets an offline alert
OFFLINE_AFTER_START_S = 15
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
        "ai_advice_on": 1,
        "ai_min_confidence_pct": 70,
    },
    "furnace": {
        "standby_after_s": 900,
        "standby_temp_c": 120,
        "temp_alarm_margin_c": 10,
    },
    # Placeholder thresholds from the research documents; confirm against each datasheet.
    "hydraulic_press": {
        "idle_after_s": 30, "sleep_after_s": 300, "max_starts_per_hour": 10,
        "allow_sleep": 0, "pressure_alarm_bar": 350, "oil_temp_alarm_c": 70,
        "oil_level_min_pct": 20,
    },
    "water_pump": {
        "idle_after_s": 30, "sleep_after_s": 300, "max_starts_per_hour": 10,
        "allow_sleep": 0, "min_flow_l_min": 20, "min_pressure_bar": 0.5, "max_pressure_bar": 10,
        "vibration_alarm_mm_s": 4.5, "dry_run_after_s": 10,
    },
}

# Only used on the Pi, so they are not sent to the machines
PI_ONLY_MACHINE_SETTINGS = {"ai_advice_on", "ai_min_confidence_pct"}
# Machine-specific process readings are validated in core.models.


# AI sleep advice: product arrivals older than this are forgotten
AI_HISTORY_S = 3600

# Machine states
MACHINE_STATES = {
    "conveyor": {"active", "idle", "eco_sleep"},
    "furnace": {"baking", "hot_idle", "standby"},
    "hydraulic_press": {"pressing", "idle", "eco_sleep"},
    "water_pump": {"running", "idle", "eco_sleep"},
}
IDLE_STATES = {"idle", "hot_idle"}
SLEEP_STATES = {"eco_sleep", "standby"}
TEMPERATURE_CHECK_STATES = {"baking", "hot_idle"}

# Clean data: status messages outside these limits are skipped
MAX_CLOCK_AHEAD_S = 60
MAX_MESSAGE_AGE_S = 3600
NOMINAL_VOLTAGE_V = {"conveyor": 12.0, "furnace": 400.0, "hydraulic_press": 400.0, "water_pump": 400.0}
VOLTAGE_TOLERANCE = 0.10
MAX_POWER_W = {"conveyor": 200.0, "furnace": 5000.0, "hydraulic_press": 15000.0, "water_pump": 5500.0}
ZONE_TEMP_RANGE_C = (0.0, 500.0)
