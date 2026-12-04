"""Simulators for the hydraulic press and water pump MQTT payloads.

These are test devices only. They do not model or control real machine safety circuits.
"""
import random
import time

from simulator.machines import Machine, wobble


class HydraulicPress(Machine):
    machine_type = "hydraulic_press"

    def __init__(self, machine_id: str):
        settings = {
            "idle_after_s": 30, "sleep_after_s": 300, "max_starts_per_hour": 10,
            "allow_sleep": 0, "pressure_alarm_bar": 350, "oil_temp_alarm_c": 70,
            "oil_level_min_pct": 20,
        }
        super().__init__(machine_id, settings)
        self.state = "pressing"
        self.last_stroke_at = time.monotonic()
        self.next_stroke_at = self.last_stroke_at + 4
        self.stroke_until = 0.0
        self.stroke_count = 0
        self.pressure_bar = 120.0
        self.oil_temp_c = 48.0
        self.oil_level_pct = 92.0
        self.starts = []

    def handle_command(self, action: str) -> None:
        if self.is_estop_pressed:
            return
        now = time.monotonic()
        if action == "sleep" and self.settings.get("allow_sleep", 0) and self.state != "pressing":
            self.state = "eco_sleep"
        elif action == "wake" and self.state == "eco_sleep":
            self.state = "idle"
            self.last_stroke_at = now

    def tick(self) -> dict:
        now = time.monotonic()
        if self.state != "eco_sleep" and not self.is_estop_pressed and now >= self.next_stroke_at:
            self.stroke_until = now + 1.0
            self.last_stroke_at = now
            self.next_stroke_at = now + random.uniform(5, 12)
            self.stroke_count += 1
        pressing = now < self.stroke_until and not self.is_estop_pressed
        if self.state != "eco_sleep":
            if pressing:
                self.state = "pressing"
            elif now - self.last_stroke_at >= self.settings["sleep_after_s"] and self.settings.get("allow_sleep", 0):
                self.state = "eco_sleep"
            else:
                self.state = "idle"
        self.pressure_bar = wobble(260 if pressing else 45, 5)
        self.oil_temp_c = min(85, self.oil_temp_c + (0.015 if pressing else -0.003))
        self.oil_level_pct = wobble(self.oil_level_pct, 0.01)
        power = 9000 if pressing else (0 if self.state == "eco_sleep" else 2200)
        voltage = wobble(400, 1)
        current = power / (1.732 * voltage * 0.9) if power else 0
        msg = self.base_message(
            self.state, power, voltage, current, 0.9, pressing
        )
        msg.update({
            "pressure_bar": round(self.pressure_bar, 1),
            "oil_temp_c": round(self.oil_temp_c, 1),
            "oil_level_pct": round(self.oil_level_pct, 1),
        })
        return msg


class WaterPump(Machine):
    machine_type = "water_pump"

    def __init__(self, machine_id: str):
        settings = {
            "idle_after_s": 30, "sleep_after_s": 300, "max_starts_per_hour": 10,
            "allow_sleep": 0, "min_flow_l_min": 20, "min_pressure_bar": 0.5, "max_pressure_bar": 10,
            "vibration_alarm_mm_s": 4.5, "dry_run_after_s": 10,
        }
        super().__init__(machine_id, settings)
        self.state = "running"
        self.flow_l_min = 55.0
        self.pressure_bar = 6.0
        self.vibration_mm_s = 2.0
        self.last_demand_at = time.monotonic()
        self.low_flow_test = False
        self.high_pressure_test = False
        self.no_vibration_test = False

    def handle_command(self, action: str) -> None:
        if self.is_estop_pressed:
            return
        if action == "sleep" and self.settings.get("allow_sleep", 0):
            self.state = "eco_sleep"
            self.flow_l_min = 0
        elif action == "wake" and self.state == "eco_sleep":
            self.state = "running"
            self.last_demand_at = time.monotonic()

    def tick(self) -> dict:
        now = time.monotonic()
        if self.state != "eco_sleep":
            self.state = "running"
            self.flow_l_min = wobble(0.5 if self.low_flow_test else 55, 0.3 if self.low_flow_test else 2)
            self.pressure_bar = wobble(13 if self.high_pressure_test else 6, 0.2)
            self.vibration_mm_s = wobble(6 if self.no_vibration_test else 2, 0.2)
        else:
            self.flow_l_min = 0
        power = 0 if self.state == "eco_sleep" else 3200
        voltage = wobble(400, 1)
        current = power / (1.732 * voltage * 0.9) if power else 0
        msg = self.base_message(self.state, power, voltage, current, 0.9, False)
        msg.update({
            "flow_l_min": round(self.flow_l_min, 1),
            "pressure_bar": round(self.pressure_bar, 1),
            "vibration_mm_s": None if self.no_vibration_test else round(self.vibration_mm_s, 1),
        })
        return msg
