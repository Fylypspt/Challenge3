PRAGMA journal_mode = WAL;

-- One row per status message, kept for 7 days
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY,
    machine_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    state TEXT NOT NULL,
    power_w REAL NOT NULL,
    voltage_v REAL NOT NULL,
    current_a REAL NOT NULL,
    step_energy_wh REAL NOT NULL,
    is_product_detected INTEGER NOT NULL,
    is_estop_pressed INTEGER NOT NULL,
    pressure_bar REAL,
    oil_temp_c REAL,
    oil_level_pct REAL,
    flow_l_min REAL,
    vibration_mm_s REAL
);

CREATE INDEX IF NOT EXISTS idx_readings_machine_ts ON readings (machine_id, ts);
CREATE INDEX IF NOT EXISTS idx_readings_ts ON readings (ts);

-- After 7 days the readings become one row per minute per state
CREATE TABLE IF NOT EXISTS readings_minute (
    machine_id TEXT NOT NULL,
    minute_start TEXT NOT NULL,
    state TEXT NOT NULL,
    avg_power_w REAL NOT NULL,
    seconds INTEGER NOT NULL,
    energy_wh REAL NOT NULL,
    product_count INTEGER NOT NULL,
    start_count INTEGER NOT NULL,
    PRIMARY KEY (machine_id, minute_start, state)
);

-- Both tables together, so reports work the same for new and old data
CREATE VIEW IF NOT EXISTS all_readings AS
    SELECT machine_id, ts, state, power_w, 1 AS seconds, step_energy_wh AS energy_wh
    FROM readings
    UNION ALL
    SELECT machine_id, minute_start AS ts, state, avg_power_w AS power_w, seconds, energy_wh
    FROM readings_minute;

CREATE TABLE IF NOT EXISTS machines (
    machine_id TEXT PRIMARY KEY,
    machine_type TEXT NOT NULL CHECK (machine_type IN ('conveyor', 'furnace', 'hydraulic_press', 'water_pump')),
    first_seen TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('operator', 'manager'))
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    username TEXT NOT NULL,
    machine_id TEXT NOT NULL,
    action TEXT NOT NULL,
    result TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    machine_id TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('estop', 'temperature', 'offline', 'jam', 'press_pressure', 'oil_temperature', 'oil_level', 'pump_dry_run', 'pump_pressure', 'pump_vibration')),
    message TEXT NOT NULL,
    started_at TEXT NOT NULL,
    solved_at TEXT
);

-- Settings for the whole factory, like the electricity price
CREATE TABLE IF NOT EXISTS settings (
    name TEXT PRIMARY KEY,
    value REAL NOT NULL
);

-- Every change of the price and the CO2 factor, so past costs keep the price of that time
CREATE TABLE IF NOT EXISTS settings_history (
    name TEXT NOT NULL,
    value REAL NOT NULL,
    valid_from TEXT NOT NULL,
    PRIMARY KEY (name, valid_from)
);

-- Settings per machine, like the idle and sleep timers
CREATE TABLE IF NOT EXISTS machine_settings (
    machine_id TEXT NOT NULL,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (machine_id, name)
);

CREATE TABLE IF NOT EXISTS sessions (
    jti TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
