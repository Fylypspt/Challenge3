"""Checks for the price history, the local network rule and the offline check at startup.
Run from the backend folder:

    python -m unittest discover tests -v
"""

import sqlite3
import unittest
from datetime import date, datetime, timedelta, timezone

from core import live
from core.database import BEGINNING_OF_TIME, create_tables
from core.network import is_local_network
from core.reports import history, local_day_bounds, machine_summary
from core.settings import settings_periods


def memory_database() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    create_tables(connection)
    return connection


def add_price(connection: sqlite3.Connection, price: float, valid_from: str) -> None:
    with connection:
        connection.execute(
            "INSERT OR REPLACE INTO settings_history (name, value, valid_from) VALUES ('price_eur_per_kwh', ?, ?)",
            (price, valid_from),
        )


def add_hour_of_readings(connection: sqlite3.Connection, start: datetime, power_w: float) -> None:
    """One hour at power_w as per minute rows, the way old data is stored."""
    with connection:
        for minute in range(60):
            ts = (start + timedelta(minutes=minute)).isoformat()
            connection.execute(
                "INSERT INTO readings_minute VALUES ('conveyor_1', ?, 'active', ?, 60, ?, 0, 0)",
                (ts, power_w, power_w / 60),
            )


class PriceHistory(unittest.TestCase):
    def test_new_database_starts_with_the_default_price(self):
        connection = memory_database()
        rows = connection.execute("SELECT name, value, valid_from FROM settings_history ORDER BY name").fetchall()
        self.assertEqual([(row["name"], row["value"], row["valid_from"]) for row in rows], [
            ("co2_kg_per_kwh", 0.20, BEGINNING_OF_TIME),
            ("price_eur_per_kwh", 0.18, BEGINNING_OF_TIME),
        ])

    def test_periods_split_at_a_price_change(self):
        connection = memory_database()
        add_price(connection, 0.25, "2026-11-10T12:00:00+00:00")
        periods = settings_periods("2026-11-10T00:00:00+00:00", "2026-11-11T00:00:00+00:00", connection)
        self.assertEqual([(start, end, values["price_eur_per_kwh"]) for start, end, values in periods], [
            ("2026-11-10T00:00:00+00:00", "2026-11-10T12:00:00+00:00", 0.18),
            ("2026-11-10T12:00:00+00:00", "2026-11-11T00:00:00+00:00", 0.25),
        ])

    def test_a_new_price_does_not_change_older_costs(self):
        connection = memory_database()
        day = date(2026, 11, 10)
        day_start = datetime.fromisoformat(local_day_bounds(day)[0])
        # 40 W for one hour before the change and one hour after: 0.04 kWh each
        add_hour_of_readings(connection, day_start + timedelta(hours=8), 40)
        add_hour_of_readings(connection, day_start + timedelta(hours=14), 40)
        add_price(connection, 0.25, (day_start + timedelta(hours=12)).isoformat())

        rows = history("day", day, day, None, connection)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]["energy_kwh"], 0.08)
        self.assertAlmostEqual(rows[0]["cost_eur"], 0.04 * 0.18 + 0.04 * 0.25)

        start, end = local_day_bounds(day)
        self.assertAlmostEqual(machine_summary("conveyor_1", start, end, connection)["cost_eur"], 0.04 * 0.18 + 0.04 * 0.25)


class LocalNetwork(unittest.TestCase):
    def test_factory_network_and_the_pi_itself(self):
        for host in ["127.0.0.1", "::1", "10.42.0.23", "192.168.1.40", "172.16.5.9", "::ffff:192.168.1.40"]:
            self.assertTrue(is_local_network(host), host)

    def test_tailscale_internet_and_unknown(self):
        for host in ["100.101.102.103", "fd7a:115c:a1e0::1", "8.8.8.8", "", None, "not-an-ip"]:
            self.assertFalse(is_local_network(host), host)


class OfflineAtStartup(unittest.TestCase):
    def setUp(self):
        live.last_received.clear()

    def tearDown(self):
        live.last_received.clear()

    def test_known_machine_is_watched_after_the_grace_time(self):
        now = datetime.now(timezone.utc)
        live.watch_known_machines(["furnace_1"], now)
        waited = (now - live.last_received["furnace_1"]).total_seconds()
        # It counts as offline once OFFLINE_AFTER_S has passed since this time, so after OFFLINE_AFTER_START_S
        self.assertAlmostEqual(waited + live.OFFLINE_AFTER_START_S, live.OFFLINE_AFTER_S, places=3)

    def test_machine_that_already_sent_data_keeps_its_time(self):
        seen = datetime.now(timezone.utc) - timedelta(seconds=2)
        live.last_received["conveyor_1"] = seen
        live.watch_known_machines(["conveyor_1"], datetime.now(timezone.utc))
        self.assertEqual(live.last_received["conveyor_1"], seen)


if __name__ == "__main__":
    unittest.main()
