"""Checks that wrong status messages are skipped. Run from the backend folder:

    python -m unittest discover tests -v
"""

import json
import unittest
from datetime import datetime, timedelta, timezone

from core import data_quality
from core.energy import is_repeat, last_ts
from core.models import read_status


def now_iso(offset_s: float = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=offset_s)).isoformat()


def conveyor_message(**changes) -> dict:
    message = {
        "machine_id": "conveyor_1",
        "machine_type": "conveyor",
        "ts": now_iso(),
        "state": "active",
        "power_w": 40.0,
        "voltage_v": 12.1,
        "current_a": 3.3,
        "power_factor": 1.0,
        "is_product_detected": False,
        "is_estop_pressed": False,
        "belt_speed_pct": 60,
    }
    message.update(changes)
    return message


def furnace_message(**changes) -> dict:
    message = {
        "machine_id": "furnace_1",
        "machine_type": "furnace",
        "ts": now_iso(),
        "state": "baking",
        "power_w": 2400.0,
        "voltage_v": 400.0,
        "current_a": 3.6,
        "power_factor": 0.96,
        "is_product_detected": True,
        "is_estop_pressed": False,
        "zone_temps_c": [189.5, 190.2, 191.0],
        "setpoint_c": 190.0,
        "recipe": "bread",
    }
    message.update(changes)
    return message


def send(message: dict | bytes, topic: str | None = None):
    payload = message if isinstance(message, bytes) else json.dumps(message).encode()
    machine_id = topic or (message["machine_id"] if isinstance(message, dict) else "conveyor_1")
    return read_status(f"factory/{machine_id}/status", payload)


class GoodMessages(unittest.TestCase):
    def test_conveyor_is_accepted(self):
        self.assertIsNotNone(send(conveyor_message()))

    def test_furnace_is_accepted(self):
        self.assertIsNotNone(send(furnace_message()))

    def test_estop_with_zero_power_is_accepted(self):
        self.assertIsNotNone(send(conveyor_message(power_w=0, current_a=0, is_estop_pressed=True)))

    def test_time_without_time_zone_is_read_as_utc(self):
        naive = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
        status = send(conveyor_message(ts=naive))
        self.assertEqual(status.ts.tzinfo, timezone.utc)


class WrongMessages(unittest.TestCase):
    def assert_skipped(self, message, reason: str, topic: str | None = None):
        before = data_quality.skipped
        self.assertIsNone(send(message, topic))
        self.assertEqual(data_quality.skipped, before + 1)
        self.assertIn(reason, data_quality.problems)

    def test_not_json(self):
        self.assert_skipped(b"hello", "not valid JSON")

    def test_missing_field(self):
        message = conveyor_message()
        del message["power_w"]
        self.assert_skipped(message, "power_w")

    def test_unknown_machine_type(self):
        self.assert_skipped(conveyor_message(machine_type="robot"), "machine_type")

    def test_bad_machine_id(self):
        self.assert_skipped(conveyor_message(machine_id="Conveyor 1!"), "machine_id", topic="x")

    def test_machine_id_not_matching_topic(self):
        self.assert_skipped(conveyor_message(), "machine_id does not match topic", topic="furnace_1")

    def test_state_of_other_machine_type(self):
        self.assert_skipped(conveyor_message(state="baking"), "state")

    def test_made_up_state(self):
        self.assert_skipped(furnace_message(state="sleeping"), "state")

    def test_negative_power(self):
        self.assert_skipped(conveyor_message(power_w=-5), "power_w")

    def test_too_much_power(self):
        self.assert_skipped(conveyor_message(power_w=900), "power_w")

    def test_not_a_number(self):
        # json.dumps writes NaN, like a broken sensor reading could
        self.assert_skipped(json.dumps(conveyor_message(power_w=float("nan"))).encode(), "power_w")

    def test_voltage_too_low(self):
        self.assert_skipped(furnace_message(voltage_v=230), "voltage_v")

    def test_voltage_too_high(self):
        self.assert_skipped(conveyor_message(voltage_v=24), "voltage_v")

    def test_power_factor_above_one(self):
        self.assert_skipped(furnace_message(power_factor=1.4), "power_factor")

    def test_time_in_the_future(self):
        self.assert_skipped(conveyor_message(ts=now_iso(3600)), "ts")

    def test_time_too_old(self):
        self.assert_skipped(conveyor_message(ts=now_iso(-2 * 86400)), "ts")

    def test_impossible_zone_temperature(self):
        self.assert_skipped(furnace_message(zone_temps_c=[190, 9999, 190]), "zone_temps_c")

    def test_empty_zone_list(self):
        self.assert_skipped(furnace_message(zone_temps_c=[]), "zone_temps_c")

    def test_belt_speed_above_100(self):
        self.assert_skipped(conveyor_message(belt_speed_pct=150), "belt_speed_pct")


class RepeatedMessages(unittest.TestCase):
    def setUp(self):
        last_ts.clear()

    def test_first_message_is_new(self):
        self.assertFalse(is_repeat(send(conveyor_message())))

    def test_same_time_twice_is_a_repeat(self):
        status = send(conveyor_message())
        last_ts[status.machine_id] = status.ts
        self.assertTrue(is_repeat(status))

    def test_older_message_is_a_repeat(self):
        status = send(conveyor_message())
        last_ts[status.machine_id] = status.ts + timedelta(seconds=5)
        self.assertTrue(is_repeat(status))

    def test_newer_message_is_not_a_repeat(self):
        status = send(conveyor_message())
        last_ts[status.machine_id] = status.ts - timedelta(seconds=1)
        self.assertFalse(is_repeat(status))


if __name__ == "__main__":
    unittest.main()
