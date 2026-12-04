import json
import unittest
from datetime import datetime, timezone

from core.models import StatusMessage


def base(machine_id, machine_type, state):
    return {
        "machine_id": machine_id,
        "machine_type": machine_type,
        "ts": datetime.now(timezone.utc).isoformat(),
        "state": state,
        "power_w": 1000,
        "voltage_v": 400,
        "current_a": 2,
        "power_factor": 0.9,
        "is_product_detected": False,
        "is_estop_pressed": False,
    }


class ProcessMachineValidationTests(unittest.TestCase):
    def test_hydraulic_press_requires_all_process_values_when_awake(self):
        data = base("hydraulic_press_1", "hydraulic_press", "idle")
        with self.assertRaises(ValueError):
            StatusMessage.model_validate(data)

    def test_hydraulic_press_accepts_valid_payload(self):
        data = base("hydraulic_press_1", "hydraulic_press", "pressing")
        data.update(pressure_bar=250, oil_temp_c=55, oil_level_pct=90, is_product_detected=True)
        self.assertEqual(StatusMessage.model_validate(data).machine_type, "hydraulic_press")

    def test_water_pump_requires_flow_and_pressure(self):
        data = base("water_pump_1", "water_pump", "running")
        with self.assertRaises(ValueError):
            StatusMessage.model_validate(data)

    def test_water_pump_accepts_optional_vibration(self):
        data = base("water_pump_1", "water_pump", "running")
        data.update(flow_l_min=50, pressure_bar=6)
        self.assertIsNone(StatusMessage.model_validate(data).vibration_mm_s)

    def test_water_pump_rejects_pressure_above_16_bar(self):
        data = base("water_pump_1", "water_pump", "running")
        data.update(flow_l_min=50, pressure_bar=17)
        with self.assertRaises(ValueError):
            StatusMessage.model_validate(data)


if __name__ == "__main__":
    unittest.main()
