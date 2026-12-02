"""Checks for the AI sleep advice. Run from the backend folder:

    python -m unittest discover tests -v
"""

import unittest
from collections import deque
from datetime import datetime, timedelta, timezone
from unittest import mock

from core import ai_advice
from core.commands import Command, audit_action
from core.config import DEFAULT_MACHINE_SETTINGS
from core.machine_config import settings_for_machine
from core.models import StatusMessage

START = datetime.now(timezone.utc) - timedelta(minutes=30)
SETTINGS = dict(DEFAULT_MACHINE_SETTINGS["conveyor"])


def conveyor_status(at_s: float, is_product_detected: bool = False, **changes) -> StatusMessage:
    message = {
        "machine_id": "conveyor_1",
        "machine_type": "conveyor",
        "ts": START + timedelta(seconds=at_s),
        "state": "active",
        "power_w": 40.0,
        "voltage_v": 12.1,
        "current_a": 3.3,
        "power_factor": 1.0,
        "is_product_detected": is_product_detected,
        "is_estop_pressed": False,
        "belt_speed_pct": 60,
    }
    message.update(changes)
    return StatusMessage.model_validate(message)


class FakePredictor:
    def __init__(self, chance: float):
        self.chance = chance
        self.inputs: dict | None = None
        self.meta = {"horizon_seconds": 10}

    def predict(self, **inputs) -> dict:
        self.inputs = inputs
        return {"status": "ok", "probability_no_product_within_10s": self.chance}


class AdviceTestCase(unittest.TestCase):
    def setUp(self):
        ai_advice.arrivals.clear()
        ai_advice.was_detected.clear()
        self.predictor_patch = mock.patch.object(ai_advice, "predictor", FakePredictor(0.8))
        self.predictor_patch.start()
        self.starts_patch = mock.patch.object(ai_advice, "starts_in_last_hour", return_value=0)
        self.starts_patch.start()

    def tearDown(self):
        self.predictor_patch.stop()
        self.starts_patch.stop()

    def send_products(self, *times_s: float) -> None:
        """Each product blocks the sensor for one message, then the sensor is free again."""
        for at_s in times_s:
            ai_advice.advice_for(conveyor_status(at_s, is_product_detected=True), SETTINGS)
            ai_advice.advice_for(conveyor_status(at_s + 1), SETTINGS)


class ProductCounting(AdviceTestCase):
    def test_a_product_counts_once_while_it_blocks_the_sensor(self):
        for at_s in (0, 1, 2):
            ai_advice.advice_for(conveyor_status(at_s, is_product_detected=True), SETTINGS)
        self.assertEqual(len(ai_advice.arrivals["conveyor_1"]), 1)

    def test_products_older_than_an_hour_are_forgotten(self):
        self.send_products(0, 10)
        # An hour later is in the future for the live-data check, so this message skips that check
        later = conveyor_status(30).model_copy(update={"ts": START + timedelta(seconds=3700)})
        ai_advice.remember_product(later)
        self.assertEqual(len(ai_advice.arrivals["conveyor_1"]), 0)


class ModelInputs(unittest.TestCase):
    def test_the_three_numbers(self):
        times = deque(START + timedelta(seconds=s) for s in (0, 10, 30, 70))
        inputs = ai_advice.model_inputs(times, START + timedelta(seconds=82))
        self.assertEqual(inputs, {
            "seconds_since_product_s": 12.0,
            "products_per_min": 2.0,  # at 30 s and 70 s, not the one 82 s ago
            "avg_interval_s": 70 / 3,
        })

    def test_needs_two_products(self):
        self.assertIsNone(ai_advice.model_inputs(deque([START]), START))


class Advice(AdviceTestCase):
    def test_advised_above_the_minimum_confidence(self):
        self.send_products(0, 10)
        advice = ai_advice.advice_for(conveyor_status(30), SETTINGS)
        self.assertEqual(advice, {"is_advised": True, "chance_pct": 80, "horizon_s": 10})
        self.assertEqual(ai_advice.predictor.inputs["seconds_since_product_s"], 20.0)

    def test_not_advised_below_the_minimum_confidence(self):
        self.send_products(0, 10)
        advice = ai_advice.advice_for(conveyor_status(30), {**SETTINGS, "ai_min_confidence_pct": 85})
        self.assertEqual(advice, {"is_advised": False, "chance_pct": 80, "horizon_s": 10})

    def test_not_advised_when_the_starts_are_used_up(self):
        self.send_products(0, 10)
        with mock.patch.object(ai_advice, "starts_in_last_hour", return_value=SETTINGS["max_starts_per_hour"]):
            advice = ai_advice.advice_for(conveyor_status(30), SETTINGS)
        self.assertEqual(advice, {"is_advised": False, "chance_pct": 80, "horizon_s": 10})

    def test_waits_for_enough_products(self):
        self.send_products(0)
        self.assertEqual(ai_advice.advice_for(conveyor_status(5), SETTINGS), {"is_advised": False, "chance_pct": None, "horizon_s": 10})

    def test_no_advice_while_a_product_is_on_the_sensor(self):
        self.send_products(0, 10)
        advice = ai_advice.advice_for(conveyor_status(30, is_product_detected=True), SETTINGS)
        self.assertFalse(advice["is_advised"])

    def test_nothing_when_turned_off_asleep_or_emergency_stop(self):
        self.send_products(0, 10)
        self.assertIsNone(ai_advice.advice_for(conveyor_status(30), {**SETTINGS, "ai_advice_on": 0}))
        self.assertIsNone(ai_advice.advice_for(conveyor_status(31, state="eco_sleep"), SETTINGS))
        self.assertIsNone(ai_advice.advice_for(conveyor_status(32, is_estop_pressed=True), SETTINGS))

    def test_products_are_still_counted_while_turned_off(self):
        off = {**SETTINGS, "ai_advice_on": 0}
        ai_advice.advice_for(conveyor_status(0, is_product_detected=True), off)
        self.assertEqual(len(ai_advice.arrivals["conveyor_1"]), 1)

    def test_nothing_without_a_model(self):
        self.send_products(0, 10)
        with mock.patch.object(ai_advice, "predictor", None):
            self.assertIsNone(ai_advice.advice_for(conveyor_status(30), SETTINGS))


class GeorgisModel(unittest.TestCase):
    """Loads the real model file from backend/ai, the way main.py does at startup."""

    def test_the_real_model_loads_and_answers(self):
        with mock.patch.object(ai_advice, "predictor", None), mock.patch.object(ai_advice, "load_error", None):
            ai_advice.load_model()
            self.assertIsNone(ai_advice.load_error)
            result = ai_advice.predictor.predict(seconds_since_product_s=30, products_per_min=3, avg_interval_s=5)
            horizon = ai_advice.horizon_s()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(horizon, 10)
        self.assertGreater(result["probability_no_product_within_10s"], 0.7)


class KeptOnThePi(unittest.TestCase):
    def test_ai_settings_are_not_sent_to_the_machine(self):
        with mock.patch("core.machine_config.get_machine_settings", return_value=SETTINGS):
            sent = settings_for_machine("conveyor_1", "conveyor")
        self.assertNotIn("ai_advice_on", sent)
        self.assertNotIn("ai_min_confidence_pct", sent)
        self.assertEqual(sent["sleep_after_s"], SETTINGS["sleep_after_s"])

    def test_audit_log_notes_sleep_via_ai_advice(self):
        self.assertEqual(audit_action(Command(action="sleep", source="ai_advice")), "sleep via AI advice")
        self.assertEqual(audit_action(Command(action="sleep")), "sleep")
        self.assertEqual(audit_action(Command(action="wake", source="ai_advice")), "wake")


if __name__ == "__main__":
    unittest.main()
