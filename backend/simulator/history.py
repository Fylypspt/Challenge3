"""Fills the database with months of made up history for conveyor_1 and furnace_1.

Every day gets a scenario (normal, busy, quiet, one shift, saturday or closed) and random
incidents (a jam, an emergency stop, a furnace zone that gets too hot, a machine that goes
offline, a power cut). The first weeks run without eco sleep, like the factory before Green
Factory, so the history shows the savings start.

The data has the same shape as real data: the last 7 days one row per second, older days one
row per minute per state (what the nightly cleanup would have made), plus the alerts.

Stop FastAPI first, then from the backend folder:

    python -m simulator.history --days 90

Try it on a copy first with --database, and use --replace to remove data that is already in
the same period (a backup of the database is made first).
"""

import argparse
import bisect
import random
import sqlite3
import sys
import time as stopwatch
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

from core.config import DATABASE_FILE, DEFAULT_MACHINE_SETTINGS, KEEP_PER_SECOND_DAYS, OFFLINE_AFTER_S, SCHEMA_FILE
from simulator.machines import BUSY_GAP_S, BUSY_PRODUCTS, QUIET_GAP_S, Conveyor, Furnace

# Before Green Factory the belt never sleeps and the furnace only goes to standby hours after the last product
BASELINE_SETTINGS = {
    "conveyor": {**DEFAULT_MACHINE_SETTINGS["conveyor"], "sleep_after_s": None},
    "furnace": {**DEFAULT_MACHINE_SETTINGS["furnace"], "standby_after_s": 3 * 3600},
}

FURNACE_PREHEAT_S = 900
FURNACE_REHEAT_S = 300
FURNACE_SETPOINT_C = 190.0

WEEKDAY_SCENARIOS = {"normal": 55, "busy": 15, "quiet": 15, "one shift": 10, "closed": 5}
SATURDAY_SCENARIOS = {"saturday": 50, "closed": 50}

# Opening hours per scenario, in local time
SHIFTS = {
    "normal": [(6, 22)],
    "busy": [(6, 22)],
    "quiet": [(6, 22)],
    "one shift": [(6, 14)],
    "saturday": [(7, 13)],
    "closed": [],
}
BREAKS = [((10, 0), (10, 15)), ((12, 0), (12, 30)), ((18, 0), (18, 30))]

# Chance per open day, and shortest and longest duration in minutes
INCIDENTS = {
    "jam": (0.25, 1, 15),
    "estop": (0.08, 1, 20),
    "hot zone": (0.08, 5, 40),
    "offline": (0.05, 2, 60),
    "power cut": (0.02, 10, 90),
}


class Traffic(NamedTuple):
    stretch: tuple[int, int]  # products in a busy stretch
    gap_s: tuple[float, float]  # seconds between products in a stretch
    quiet_s: tuple[float, float]  # seconds between two stretches
    pause_chance: float  # chance after each product of a long pause, like a changeover
    pause_min: tuple[float, float]


CONVEYOR_TRAFFIC = {
    "normal": Traffic(BUSY_PRODUCTS, BUSY_GAP_S, QUIET_GAP_S, 0.004, (3, 25)),
    "busy": Traffic((20, 50), BUSY_GAP_S, (20, 60), 0.001, (2, 10)),
    "quiet": Traffic((3, 8), (4, 10), (60, 400), 0.01, (5, 40)),
}
FURNACE_TRAFFIC = {
    "normal": Traffic((10, 30), (BUSY_GAP_S[0] * 4, BUSY_GAP_S[1] * 4), (90, 180), 0.01, (10, 45)),
    "busy": Traffic((30, 60), (BUSY_GAP_S[0] * 4, BUSY_GAP_S[1] * 4), (60, 120), 0.003, (5, 20)),
    "quiet": Traffic((3, 10), (20, 40), (180, 600), 0.03, (15, 60)),
}
TRAFFIC_OF_SCENARIO = {"normal": "normal", "busy": "busy", "quiet": "quiet", "one shift": "normal", "saturday": "quiet"}


class Piece(NamedTuple):
    """A stretch of time in one state. Times are Unix seconds."""

    start: int
    end: int
    state: str
    power_w: float
    is_estop: bool = False
    is_jammed: bool = False


class Incident(NamedTuple):
    kind: str
    machine_id: str
    start: int
    end: int


class DayPlan(NamedTuple):
    day: date
    scenario: str
    open_hours: list[tuple[int, int]]  # shifts without the breaks
    shifts: list[tuple[int, int]]
    incidents: list[Incident]
    is_eco_on: bool


def local_ts(day: date, hour: int, minute: int = 0) -> int:
    return int(datetime.combine(day, time(hour, minute)).astimezone().timestamp())


def iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def pick(rng: random.Random, weights: dict[str, int]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def overlaps(start: int, end: int, intervals: list[tuple[int, int]]) -> bool:
    return any(start < other_end and other_start < end for other_start, other_end in intervals)


# Planning a day

def plan_day(rng: random.Random, day: date, is_eco_on: bool, conveyor_id: str, furnace_id: str) -> DayPlan:
    weekday = day.weekday()
    if weekday == 6:
        scenario = "closed"
    elif weekday == 5:
        scenario = pick(rng, SATURDAY_SCENARIOS)
    else:
        scenario = pick(rng, WEEKDAY_SCENARIOS)

    shifts = [(local_ts(day, start), local_ts(day, end)) for start, end in SHIFTS[scenario]]
    open_hours = []
    for shift_start, shift_end in shifts:
        cursor = shift_start
        for (start_h, start_m), (end_h, end_m) in BREAKS:
            break_start, break_end = local_ts(day, start_h, start_m), local_ts(day, end_h, end_m)
            if shift_start <= break_start and break_end <= shift_end:
                open_hours.append((cursor, break_start))
                cursor = break_end
        open_hours.append((cursor, shift_end))

    incidents = plan_incidents(rng, shifts, conveyor_id, furnace_id) if shifts else []
    return DayPlan(day, scenario, open_hours, shifts, incidents, is_eco_on)


def plan_incidents(rng: random.Random, shifts: list[tuple[int, int]], conveyor_id: str, furnace_id: str) -> list[Incident]:
    machines_for = {
        "jam": [conveyor_id],
        "estop": [conveyor_id, furnace_id],
        "hot zone": [furnace_id],
        "offline": [conveyor_id, furnace_id],
        "power cut": [conveyor_id],  # placed once, then copied to every machine
    }
    taken: dict[str, list[tuple[int, int]]] = defaultdict(list)
    incidents = []
    for kind, (chance, shortest_min, longest_min) in INCIDENTS.items():
        for machine_id in machines_for[kind]:
            if not machine_id or rng.random() >= chance:
                continue
            for _ in range(10):
                duration = int(rng.uniform(shortest_min, longest_min) * 60)
                shift_start, shift_end = rng.choice(shifts)
                if shift_end - shift_start <= duration:
                    continue
                start = int(rng.uniform(shift_start, shift_end - duration))
                end = start + duration
                targets = [conveyor_id, furnace_id] if kind == "power cut" else [machine_id]
                targets = [target for target in targets if target]
                if any(overlaps(start, end, taken[target]) for target in targets):
                    continue
                for target in targets:
                    taken[target].append((start, end))
                    incidents.append(Incident(kind, target, start, end))
                break
    return sorted(incidents, key=lambda incident: incident.start)


def product_times(rng: random.Random, open_hours: list[tuple[int, int]], traffic: Traffic) -> list[int]:
    times = []
    for start, end in open_hours:
        t = start + rng.uniform(5, 60)
        left = rng.randint(*traffic.stretch)
        while t < end:
            times.append(int(t))
            if rng.random() < traffic.pause_chance:
                t += rng.uniform(*traffic.pause_min) * 60
            elif left > 0:
                left -= 1
                t += rng.uniform(*traffic.gap_s)
            else:
                left = rng.randint(*traffic.stretch)
                t += rng.uniform(*traffic.quiet_s)
    return sorted(set(times))


# Turning a plan into states

def cut_out(pieces: list[Piece], start: int, end: int, replacement: Piece | None) -> list[Piece]:
    """Replace everything between start and end with one piece, or with nothing (no data)."""
    before, after = [], []
    for piece in pieces:
        if piece.end <= start:
            before.append(piece)
        elif piece.start >= end:
            after.append(piece)
        else:
            if piece.start < start:
                before.append(piece._replace(end=start))
            if piece.end > end:
                after.append(piece._replace(start=end))
    return before + ([replacement] if replacement else []) + after


def state_at(pieces: list[Piece], t: int, starts: list[int] | None = None) -> Piece | None:
    """The piece that covers time t. Pass the start times when asking many times, that's much faster."""
    starts = starts if starts is not None else [piece.start for piece in pieces]
    index = bisect.bisect_right(starts, t) - 1
    if index >= 0 and pieces[index].start <= t < pieces[index].end:
        return pieces[index]
    return None


def stops(incidents: list[Incident]) -> list[tuple[int, int]]:
    """Times the machine can't make products."""
    return [(incident.start, incident.end) for incident in incidents if incident.kind in ("jam", "estop", "power cut")]


def build_conveyor(day_start: int, day_end: int, products: list[int], incidents: list[Incident], settings: dict):
    """States of the belt over one day. Returns the pieces, the product times and the times it woke up."""
    stopped = stops(incidents)
    products = [t for t in products if not overlaps(t, t + 1, stopped)]
    events = sorted([(t, "product") for t in products] + [(end, "reset") for _, end in stopped])

    idle_after, sleep_after = settings["idle_after_s"], settings["sleep_after_s"]
    max_starts = settings["max_starts_per_hour"]
    pieces: list[Piece] = []
    wakes: list[int] = []

    def add(start: int, end: int, state: str) -> None:
        if end > start:
            pieces.append(Piece(start, end, state, Conveyor.POWER_W[state]))

    def may_sleep_from(t: int) -> int:
        recent = [wake for wake in wakes if wake > t - 3600]
        return t if len(recent) < max_starts else recent[-max_starts] + 3600

    first = events[0][0] if events else day_end
    add(day_start, first, "eco_sleep" if sleep_after is not None else "idle")
    for index, (t, kind) in enumerate(events):
        until = events[index + 1][0] if index + 1 < len(events) else day_end
        if kind == "product" and pieces and pieces[-1].state == "eco_sleep" and pieces[-1].end == t:
            wakes.append(t)
        idle_at = min(t + idle_after, until)
        sleep_at = until if sleep_after is None else min(max(may_sleep_from(t + sleep_after), idle_at), until)
        add(t, idle_at, "active")
        add(idle_at, sleep_at, "idle")
        add(sleep_at, until, "eco_sleep")

    for incident in incidents:
        if incident.kind == "estop":
            current = state_at(pieces, incident.start)
            state = current.state if current else "idle"
            pieces = cut_out(pieces, incident.start, incident.end, Piece(incident.start, incident.end, state, 0.0, is_estop=True))
        elif incident.kind == "jam":
            pieces = cut_out(
                pieces, incident.start, incident.end,
                Piece(incident.start, incident.end, "active", Conveyor.POWER_W["active"], is_jammed=True),
            )
    return pieces, products, wakes


def build_furnace(day_start: int, day_end: int, products: list[int], incidents: list[Incident], shifts, settings: dict):
    """States of the furnace over one day. It preheats before each shift and reheats after standby."""
    stopped = stops(incidents)
    events = [(t, "product") for t in products if not overlaps(t, t + 1, stopped)]
    events += [(max(day_start, start - FURNACE_PREHEAT_S), "preheat") for start, _ in shifts]
    events += [(end, "reheat") for _, end in stopped]
    events.sort()

    standby_after = settings["standby_after_s"]
    heating_w = Furnace.POWER_W["heating"]
    pieces: list[Piece] = []
    baked: list[int] = []
    cursor = day_start
    hot_since: int | None = None  # last product or the moment it was warm again
    baking_until = day_start

    def emit_until(t: int) -> None:
        nonlocal cursor
        if t <= cursor:
            return
        if hot_since is None:
            pieces.append(Piece(cursor, t, "standby", Furnace.POWER_W["standby"]))
        else:
            standby_at = hot_since + standby_after
            for state, start, end in (
                ("baking", cursor, min(baking_until, t)),
                ("hot_idle", max(cursor, baking_until), min(standby_at, t)),
                ("standby", max(cursor, standby_at), t),
            ):
                if end > start:
                    pieces.append(Piece(start, end, state, Furnace.POWER_W[state]))
        cursor = t

    def is_cold(t: int) -> bool:
        return hot_since is None or t >= hot_since + standby_after

    for t, kind in events:
        if t < cursor:
            continue  # still heating up, products wait
        emit_until(t)
        if kind == "preheat" and not is_cold(t):
            continue
        if kind in ("preheat", "reheat") or is_cold(t):
            heat_s = FURNACE_PREHEAT_S if kind == "preheat" else FURNACE_REHEAT_S
            end = min(t + heat_s, day_end)
            pieces.append(Piece(t, end, "hot_idle", heating_w))
            cursor = hot_since = baking_until = end
            if kind == "product" and end < day_end:
                baked.append(end)
                baking_until = end + Furnace.BAKE_TIME_S
            continue
        baked.append(t)
        hot_since, baking_until = t, t + Furnace.BAKE_TIME_S
    emit_until(day_end)

    for incident in incidents:
        if incident.kind == "estop":
            current = state_at(pieces, incident.start)
            state = current.state if current else "standby"
            pieces = cut_out(pieces, incident.start, incident.end, Piece(incident.start, incident.end, state, 0.0, is_estop=True))
    return pieces, baked, []


def simulate_day(rng: random.Random, plan: DayPlan, conveyor_id: str, furnace_id: str) -> dict[str, tuple]:
    """Pieces, products and wake-ups per machine for one day. Closed days have no data."""
    if not plan.shifts:
        return {}
    day_start = local_ts(plan.day, 0)
    day_end = int(datetime.combine(plan.day + timedelta(days=1), time.min).astimezone().timestamp())
    traffic = TRAFFIC_OF_SCENARIO[plan.scenario]
    result = {}
    for machine_id, machine_type in ((conveyor_id, "conveyor"), (furnace_id, "furnace")):
        if not machine_id:
            continue
        settings = DEFAULT_MACHINE_SETTINGS[machine_type] if plan.is_eco_on else BASELINE_SETTINGS[machine_type]
        incidents = [incident for incident in plan.incidents if incident.machine_id == machine_id]
        if machine_type == "conveyor":
            products = product_times(rng, plan.open_hours, CONVEYOR_TRAFFIC[traffic])
            pieces, products, wakes = build_conveyor(day_start, day_end, products, incidents, settings)
        else:
            products = product_times(rng, plan.open_hours, FURNACE_TRAFFIC[traffic])
            pieces, products, wakes = build_furnace(day_start, day_end, products, incidents, plan.shifts, settings)
        for incident in incidents:
            if incident.kind in ("offline", "power cut"):
                pieces = cut_out(pieces, incident.start, incident.end, None)
        starts = [piece.start for piece in pieces]
        products = [t for t in products if state_at(pieces, t, starts)]
        result[machine_id] = (machine_type, pieces, products, wakes)
    return result


# Turning states into database rows

def noisy_power(rng: random.Random, machine_type: str, piece: Piece, spread_factor: float = 1.0) -> float:
    if piece.is_estop:
        return 0.0
    if machine_type == "conveyor":
        spread = 0.3 if piece.state == "eco_sleep" else 1.5
    else:
        spread = 60 if piece.power_w == Furnace.POWER_W["heating"] else 40
    return round(max(piece.power_w + rng.uniform(-spread, spread) * spread_factor, 0), 1)


def second_rows(rng: random.Random, machine_id: str, machine_type: str, pieces, products, start: int, end: int):
    """One row per second between start and end, like save_reading makes them."""
    detected = set()
    for index, t in enumerate(products):
        next_gap = products[index + 1] - t if index + 1 < len(products) else 10
        for offset in range(1 if next_gap < 3 else rng.choice((1, 2))):
            detected.add(t + offset)

    rows = []
    previous_t = None
    for piece in pieces:
        for t in range(max(piece.start, start), min(piece.end, end)):
            power_w = noisy_power(rng, machine_type, piece)
            if machine_type == "conveyor":
                voltage_v = round(12.1 + rng.uniform(-0.1, 0.1), 1)
                current_a = round(power_w / voltage_v, 2)
            else:
                voltage_v = round(Furnace.VOLTAGE_V + rng.uniform(-2, 2), 1)
                current_a = round(power_w / (1.732 * voltage_v * Furnace.POWER_FACTOR), 2)
            step_wh = power_w / 3600 if previous_t == t - 1 else 0.0
            previous_t = t
            rows.append((
                machine_id, iso(t), piece.state, power_w, voltage_v, current_a, step_wh,
                int(piece.is_jammed or t in detected), int(piece.is_estop),
            ))
    return rows


def minute_rows(rng: random.Random, machine_id: str, machine_type: str, pieces, products, wakes, start: int, end: int):
    """One row per minute per state between start and end, like the nightly cleanup makes them."""
    buckets: dict[tuple[int, str], list[float]] = defaultdict(lambda: [0, 0.0, 0, 0])  # seconds, power_seconds, products, starts
    for piece in pieces:
        t, piece_end = max(piece.start, start), min(piece.end, end)
        while t < piece_end:
            minute = t - t % 60
            chunk_end = min(piece_end, minute + 60)
            seconds = chunk_end - t
            bucket = buckets[(minute, piece.state)]
            bucket[0] += seconds
            bucket[1] += noisy_power(rng, machine_type, piece, spread_factor=0.1) * seconds
            t = chunk_end
    starts = [piece.start for piece in pieces]
    for t in products:
        piece = state_at(pieces, t, starts)
        if piece and start <= t < end:
            buckets[(t - t % 60, piece.state)][2] += 1
    for t in wakes:
        piece = state_at(pieces, t, starts)
        if piece and start <= t < end:
            buckets[(t - t % 60, piece.state)][3] += 1
    return [
        (machine_id, iso(minute), state, round(power_seconds / seconds, 2), seconds,
         power_seconds / 3600, product_count, start_count)
        for (minute, state), (seconds, power_seconds, product_count, start_count) in sorted(buckets.items())
        if seconds > 0
    ]


def alert_rows(plan: DayPlan, until: int) -> list[tuple]:
    jam_after_s = DEFAULT_MACHINE_SETTINGS["conveyor"]["jam_after_s"]
    rows = []
    for incident in plan.incidents:
        if incident.kind == "jam":
            alert = ("jam", f"A product has blocked the sensor for {jam_after_s} s", incident.start + jam_after_s)
        elif incident.kind == "estop":
            alert = ("estop", "The emergency stop is pressed", incident.start)
        elif incident.kind == "hot zone":
            temp_c = FURNACE_SETPOINT_C + random.Random(incident.start).uniform(11, 16)
            alert = ("temperature", f"Zone 2 is {temp_c:.1f} °C, the setpoint is {FURNACE_SETPOINT_C:.1f} °C", incident.start)
        else:
            alert = ("offline", "The machine stopped sending data", incident.start + OFFLINE_AFTER_S)
        alert_type, message, started = alert
        if started < until:
            solved = iso(incident.end) if incident.end <= until else None  # still open when it is happening now
            started_iso = datetime.fromtimestamp(started, timezone.utc).isoformat(timespec="seconds")
            rows.append((incident.machine_id, alert_type, message, started_iso, solved))
    return rows


# Database

def existing_rows(db: sqlite3.Connection, machine_ids: list[str], start: str, end: str) -> dict[str, int]:
    marks = ",".join("?" * len(machine_ids))
    queries = {
        "readings": f"SELECT COUNT(*) FROM readings WHERE machine_id IN ({marks}) AND ts >= ? AND ts < ?",
        "readings_minute": f"SELECT COUNT(*) FROM readings_minute WHERE machine_id IN ({marks}) AND minute_start >= ? AND minute_start < ?",
        "alerts": f"SELECT COUNT(*) FROM alerts WHERE machine_id IN ({marks}) AND started_at >= ? AND started_at < ?",
    }
    return {table: db.execute(sql, (*machine_ids, start, end)).fetchone()[0] for table, sql in queries.items()}


def remove_rows(db: sqlite3.Connection, machine_ids: list[str], start: str, end: str) -> None:
    marks = ",".join("?" * len(machine_ids))
    with db:
        db.execute(f"DELETE FROM readings WHERE machine_id IN ({marks}) AND ts >= ? AND ts < ?", (*machine_ids, start, end))
        db.execute(f"DELETE FROM readings_minute WHERE machine_id IN ({marks}) AND minute_start >= ? AND minute_start < ?", (*machine_ids, start, end))
        db.execute(f"DELETE FROM alerts WHERE machine_id IN ({marks}) AND started_at >= ? AND started_at < ?", (*machine_ids, start, end))


def make_backup(db: sqlite3.Connection, database: Path) -> Path:
    backup = database.with_name(f"{database.stem}.backup-{datetime.now():%Y%m%d-%H%M%S}.db")
    with sqlite3.connect(backup) as copy:
        db.backup(copy)
    return backup


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill the database with months of made up history")
    parser.add_argument("--days", type=int, default=90, help="how many days back from today (default 90)")
    parser.add_argument("--baseline-days", type=int, default=21, help="first days without eco sleep (default 21)")
    parser.add_argument("--seed", type=int, default=42, help="same seed, same history (default 42)")
    parser.add_argument("--database", type=Path, default=DATABASE_FILE)
    parser.add_argument("--conveyor", default="conveyor_1")
    parser.add_argument("--furnace", default="furnace_1")
    parser.add_argument("--replace", action="store_true", help="remove data already in this period, after a backup")
    parser.add_argument("--list", action="store_true", help="print the scenario and incidents of every day")
    args = parser.parse_args()

    machine_ids = [machine_id for machine_id in (args.conveyor, args.furnace) if machine_id]
    until = int(datetime.now(timezone.utc).timestamp())
    cutoff = until - KEEP_PER_SECOND_DAYS * 86400
    # Start the per second rows on a whole minute, like the nightly cleanup does, or both make a row for the same minute
    cutoff -= cutoff % 60
    today = datetime.now().astimezone().date()
    first_day = today - timedelta(days=args.days)
    range_start, range_end = iso(local_ts(first_day, 0)), iso(until)

    db = sqlite3.connect(args.database)
    db.executescript(SCHEMA_FILE.read_text())

    found = existing_rows(db, machine_ids, range_start, range_end)
    if any(found.values()):
        summary = ", ".join(f"{count} in {table}" for table, count in found.items() if count)
        if not args.replace:
            sys.exit(f"There is already data between {first_day} and now ({summary}).\n"
                     "Run again with --replace to remove it first (a backup is made).")
        backup = make_backup(db, args.database)
        print(f"Backup made: {backup.name}")
        remove_rows(db, machine_ids, range_start, range_end)
        print(f"Removed {summary}")

    with db:
        for machine_id, machine_type in ((args.conveyor, "conveyor"), (args.furnace, "furnace")):
            if machine_id:
                db.execute("INSERT OR IGNORE INTO machines (machine_id, machine_type, first_seen) VALUES (?, ?, ?)",
                           (machine_id, machine_type, range_start))

    rng = random.Random(args.seed)  # only for the small noise on the power
    started = stopwatch.monotonic()
    scenarios, incident_count = Counter(), Counter()
    totals = Counter()
    for day_number in range(args.days + 1):
        day = first_day + timedelta(days=day_number)
        # Each date gets its own random numbers, so the same seed always gives a date the same scenario
        day_rng = random.Random(f"{args.seed}-{day.isoformat()}")
        plan = plan_day(day_rng, day, day_number >= args.baseline_days, args.conveyor, args.furnace)
        scenarios[plan.scenario] += 1
        incident_count.update(incident.kind for incident in plan.incidents)
        if args.list:
            happened = ", ".join(f"{incident.kind} ({incident.machine_id})" for incident in plan.incidents)
            eco = "eco sleep on " if plan.is_eco_on else "no eco sleep"
            print(f"{day} {day:%a}  {eco}  {plan.scenario:<10} {happened}")

        machines = simulate_day(day_rng, plan, args.conveyor, args.furnace)
        with db:
            for machine_id, (machine_type, pieces, products, wakes) in machines.items():
                old = minute_rows(rng, machine_id, machine_type, pieces, products, wakes, 0, min(cutoff, until))
                new = second_rows(rng, machine_id, machine_type, pieces, products, cutoff, until)
                db.executemany("INSERT INTO readings_minute VALUES (?, ?, ?, ?, ?, ?, ?, ?)", old)
                db.executemany(
                    """INSERT INTO readings (machine_id, ts, state, power_w, voltage_v, current_a,
                       step_energy_wh, is_product_detected, is_estop_pressed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    new,
                )
                totals["readings_minute"] += len(old)
                totals["readings"] += len(new)
            alerts = [row for row in alert_rows(plan, until) if row[0] in machines]
            db.executemany("INSERT INTO alerts (machine_id, type, message, started_at, solved_at) VALUES (?, ?, ?, ?, ?)", alerts)
            totals["alerts"] += len(alerts)

    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.close()
    print(f"\nMade {args.days + 1} days of history from {first_day} until now in {stopwatch.monotonic() - started:.0f} s")
    print(f"Eco sleep is off for the first {args.baseline_days} days, then on")
    print("Days:      " + ", ".join(f"{name} {count}" for name, count in scenarios.most_common()))
    print("Incidents: " + (", ".join(f"{name} {count}" for name, count in incident_count.most_common()) or "none"))
    print(f"Rows:      {totals['readings']} per second, {totals['readings_minute']} per minute, {totals['alerts']} alerts")


if __name__ == "__main__":
    main()
