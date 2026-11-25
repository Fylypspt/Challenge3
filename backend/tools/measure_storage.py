"""Measures how much room the readings take in SQLite and how long an SD card lasts.

It makes an empty test database next to nothing else (your real database is only read),
puts one full day of simulated data in it, measures the file after every step and
calculates the rest. Run from the backend folder:

    python -m tools.measure_storage
"""

import argparse
import os
import random
import sqlite3
import tempfile
from datetime import date, timedelta
from pathlib import Path

from core.config import DATABASE_FILE, KEEP_PER_SECOND_DAYS, SCHEMA_FILE
from simulator.history import local_ts, minute_rows, plan_day, second_rows, simulate_day

MB = 1024 * 1024
GB = 1024 * MB
INSERT_SECONDS = "INSERT INTO readings (machine_id, ts, state, power_w, voltage_v, current_a, step_energy_wh, is_product_detected, is_estop_pressed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
INSERT_MINUTES = "INSERT INTO readings_minute VALUES (?, ?, ?, ?, ?, ?, ?, ?)"


def file_size(db: sqlite3.Connection, path: Path) -> int:
    # New rows first land in the -wal file, this writes them into the database file itself
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return os.path.getsize(path)


def one_normal_day(rng: random.Random) -> tuple[date, dict]:
    """A normal weekday without incidents, so both machines send data all 24 hours."""
    day = date(2026, 11, 17)  # a Tuesday
    while True:
        plan = plan_day(rng, day, True, "conveyor_1", "furnace_1")
        if plan.scenario == "normal":
            return day, simulate_day(rng, plan._replace(incidents=[]), "conveyor_1", "furnace_1")


def real_database() -> str:
    if not DATABASE_FILE.exists():
        return "  No database yet"
    db = sqlite3.connect(f"file:{DATABASE_FILE}?mode=ro", uri=True)
    seconds = db.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
    minutes = db.execute("SELECT COUNT(*) FROM readings_minute").fetchone()[0]
    size = sum(os.path.getsize(path) for path in (DATABASE_FILE, Path(f"{DATABASE_FILE}-wal")) if path.exists())
    return f"  {DATABASE_FILE.name}: {size / MB:.1f} MB, {seconds:,} per second rows, {minutes:,} per minute rows"


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure the storage of the readings")
    parser.add_argument("--card-gb", type=float, default=32, help="size of the SD card (default 32)")
    parser.add_argument("--system-gb", type=float, default=6, help="room for Raspberry Pi OS and software (default 6)")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "measure.db"
        db = sqlite3.connect(path)
        db.executescript(SCHEMA_FILE.read_text())

        print("Step 1. Make an empty database with schema.sql")
        empty = file_size(db, path)
        print(f"  Empty database: {empty:,} bytes\n")

        rng = random.Random(1)
        day, machines = one_normal_day(rng)
        start, end = local_ts(day, 0), local_ts(day + timedelta(days=1), 0)

        print(f"Step 2. Add one day of per second rows ({day}, a normal weekday, 2 machines, 24 hours)")
        seconds_rows = 0
        for machine_id, (machine_type, pieces, products, wakes) in machines.items():
            rows = second_rows(rng, machine_id, machine_type, pieces, products, start, end)
            db.executemany(INSERT_SECONDS, rows)
            seconds_rows += len(rows)
        db.commit()
        after_seconds = file_size(db, path)
        bytes_per_second_row = (after_seconds - empty) / seconds_rows
        print(f"  Rows added:       {seconds_rows:,}")
        print(f"  Database now:     {after_seconds:,} bytes (+{(after_seconds - empty) / MB:.1f} MB)")
        print(f"  Per row:          {bytes_per_second_row:.0f} bytes (data and both indexes)\n")

        print("Step 3. Add the same day as per minute rows (what the nightly cleanup keeps after 7 days)")
        minute_count = 0
        for machine_id, (machine_type, pieces, products, wakes) in machines.items():
            rows = minute_rows(rng, machine_id, machine_type, pieces, products, wakes, start, end)
            db.executemany(INSERT_MINUTES, rows)
            minute_count += len(rows)
        db.commit()
        after_minutes = file_size(db, path)
        bytes_per_minute_row = (after_minutes - after_seconds) / minute_count
        print(f"  Rows added:       {minute_count:,} (more than 1440 per machine: a minute with two states is two rows)")
        print(f"  Database now:     {after_minutes:,} bytes (+{(after_minutes - after_seconds) / MB:.1f} MB)")
        print(f"  Per row:          {bytes_per_minute_row:.0f} bytes\n")
        db.close()

    machines_measured = len(machines)
    seconds_day = (after_seconds - empty) / machines_measured  # bytes per machine per day
    minutes_day = (after_minutes - after_seconds) / machines_measured
    usable = (args.card_gb - args.system_gb) * GB * 0.8  # keep 20% free so the card stays healthy

    print("Step 4. Calculate (per machine, sending every second, 24 hours a day, 7 days a week)")
    lines = [
        ("Per second data, 1 day", seconds_day, ""),
        (f"Per second data, the {KEEP_PER_SECOND_DAYS} days we keep", seconds_day * KEEP_PER_SECOND_DAYS, "stays the same, the cleanup shrinks older days"),
        ("Per minute data, 1 day", minutes_day, ""),
        ("Per minute data, 1 year", minutes_day * 365, "keeps growing"),
    ]
    for label, size, note in lines:
        print(f"  {label + ':':<36}{size / MB:8.2f} MB  {note}".rstrip())
    print()

    print(f"Step 5. How long a {args.card_gb:.0f} GB SD card lasts")
    print(f"  Usable: ({args.card_gb:.0f} GB card - {args.system_gb:.0f} GB system) x 80% = {usable / GB:.1f} GB\n")
    print(f"  {'Machines':>8} | {'After 1 year':>12} | {'After 5 years':>13} | {'Card full after':>15}")
    print(f"  {'-' * 8}-+-{'-' * 12}-+-{'-' * 13}-+-{'-' * 15}")
    for machine_count in (2, 10, 50):
        fixed = seconds_day * KEEP_PER_SECOND_DAYS * machine_count
        per_year = minutes_day * 365 * machine_count
        years_full = (usable - fixed) / per_year
        print(f"  {machine_count:>8} | {(fixed + per_year) / MB:>9.0f} MB | {(fixed + 5 * per_year) / MB:>10.0f} MB | {years_full:>9.0f} years")

    print("\nFor comparison, your real database right now:")
    print(real_database())


if __name__ == "__main__":
    main()
