PRAGMA journal_mode = WAL;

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
    is_estop_pressed INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_readings_machine_ts ON readings (machine_id, ts);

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
