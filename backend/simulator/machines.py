import random
import time
from datetime import datetime, timezone

CONVEYOR_DEFAULTS = {"idle_after_s": 10, "sleep_after_s": 30, "max_starts_per_hour": 6, "jam_after_s": 10}
FURNACE_DEFAULTS = {"standby_after_s": 900, "standby_temp_c": 120, "temp_alarm_margin_c": 10}

# Seconds between products: a busy stretch, then a quiet one, so the belt also goes idle and to sleep
BUSY_GAP_S = (2, 6)
QUIET_GAP_S = (45, 90)
BUSY_PRODUCTS = (8, 20)

# In auto traffic the conveyor gets a steady flow, then a pause. A short pause only makes the belt idle,
# a long one lets the AI advise sleep (its model is most sure at a steady 5 to 10 products a minute).
STEADY_GAP_S = (6, 12)
STEADY_PRODUCTS = (6, 16)
SHORT_PAUSE_S = (12, 18)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def wobble(value: float, spread: float) -> float:
    return round(value + random.uniform(-spread, spread), 2)


class Machine:
    machine_type = ""

    def __init__(self, machine_id: str, settings: dict[str, float]):
        self.machine_id = machine_id
        self.settings = dict(settings)
        self.is_estop_pressed = False
        self.is_offline = False

    def apply_config(self, config: dict) -> None:
        for key, value in config.items():
            if key in self.settings:
                self.settings[key] = value

    def base_message(self, state: str, power_w: float, voltage_v: float, current_a: float, power_factor: float, is_product_detected: bool) -> dict:
        return {
            "machine_id": self.machine_id,
            "machine_type": self.machine_type,
            "ts": utc_now(),
            "state": state,
            "power_w": round(max(power_w, 0), 1),
            "voltage_v": round(voltage_v, 1),
            "current_a": round(max(current_a, 0), 2),
            "power_factor": power_factor,
            "is_product_detected": is_product_detected,
            "is_estop_pressed": self.is_estop_pressed,
        }


class Conveyor(Machine):
    machine_type = "conveyor"
    POWER_W = {"active": 40.0, "idle": 18.0, "eco_sleep": 2.0}

    def __init__(self, machine_id: str):
        super().__init__(machine_id, CONVEYOR_DEFAULTS)
        self.state = "active"
        self.belt_speed_pct = 60
        self.last_product_at = time.monotonic()
        self.next_product_at = time.monotonic() + 2
        self.products_left_in_stretch = random.randint(*STEADY_PRODUCTS)
        self.sensor_blocked_until = 0.0
        self.starts: list[float] = []
        self.is_jammed = False
        self.traffic = "auto"

    def handle_command(self, action: str) -> None:
        if self.is_estop_pressed:
            return
        if action == "sleep":
            # Same rule as the automatic eco sleep: no sleep when waking up again would pass the limit
            if self.can_sleep_again(time.monotonic()):
                self.state = "eco_sleep"
        elif action == "wake" and self.state == "eco_sleep":
            self.wake_up(time.monotonic())

    def wake_up(self, now: float) -> None:
        self.state = "active"
        self.last_product_at = now
        self.starts.append(now)

    def schedule_next_product(self, now: float) -> None:
        if self.traffic == "busy":
            gap = random.uniform(*BUSY_GAP_S)
        elif self.traffic == "quiet":
            gap = random.uniform(*QUIET_GAP_S)
        elif self.products_left_in_stretch > 0:
            self.products_left_in_stretch -= 1
            gap = random.uniform(*STEADY_GAP_S)
        else:
            self.products_left_in_stretch = random.randint(*STEADY_PRODUCTS)
            gap = random.uniform(*random.choice([SHORT_PAUSE_S, QUIET_GAP_S]))
        self.next_product_at = now + gap

    def can_sleep_again(self, now: float) -> bool:
        self.starts = [start for start in self.starts if now - start < 3600]
        return len(self.starts) < self.settings["max_starts_per_hour"]

    def tick(self) -> dict:
        now = time.monotonic()

        if not self.is_estop_pressed and not self.is_jammed and now >= self.next_product_at:
            if self.state == "eco_sleep":
                self.wake_up(now)
            self.sensor_blocked_until = now + random.uniform(0.6, 1.5)
            self.last_product_at = now
            self.schedule_next_product(now)

        is_product_detected = self.is_jammed or now < self.sensor_blocked_until

        if not self.is_estop_pressed and not self.is_jammed and self.state != "eco_sleep":
            quiet_s = now - self.last_product_at
            if quiet_s >= self.settings["sleep_after_s"] and self.can_sleep_again(now):
                self.state = "eco_sleep"
            elif quiet_s >= self.settings["idle_after_s"]:
                self.state = "idle"
            else:
                self.state = "active"

        if self.is_estop_pressed:
            power_w, belt_speed_pct = 0.0, 0
        else:
            power_w = wobble(self.POWER_W[self.state], 1.5 if self.state != "eco_sleep" else 0.3)
            belt_speed_pct = 0 if self.state == "eco_sleep" else self.belt_speed_pct

        voltage_v = wobble(12.1, 0.1)
        message = self.base_message(self.state, power_w, voltage_v, power_w / voltage_v, 1.0, is_product_detected)
        message["belt_speed_pct"] = belt_speed_pct
        return message


class Furnace(Machine):
    machine_type = "furnace"
    POWER_W = {"baking": 2400.0, "hot_idle": 1800.0, "standby": 600.0, "heating": 3000.0}
    VOLTAGE_V = 400.0
    POWER_FACTOR = 0.96
    BAKE_TIME_S = 60
    ZONES = 3

    def __init__(self, machine_id: str):
        super().__init__(machine_id, FURNACE_DEFAULTS)
        self.state = "baking"
        self.recipe = "bread"
        self.setpoint_c = 190.0
        self.zone_temps_c = [self.setpoint_c + random.uniform(-3, 3) for _ in range(self.ZONES)]
        self.last_product_at = time.monotonic()
        self.next_product_at = time.monotonic() + 5
        self.sensor_blocked_until = 0.0
        self.too_hot_zone: int | None = None
        self.traffic = "auto"

    def handle_command(self, action: str) -> None:
        if self.is_estop_pressed:
            return
        if action == "sleep":
            self.state = "standby"
        elif action == "wake" and self.state == "standby":
            self.state = "hot_idle"
            self.last_product_at = time.monotonic()

    def target_temp_c(self) -> float:
        if self.is_estop_pressed:
            return 20.0
        if self.state == "standby":
            return float(self.settings["standby_temp_c"])
        return self.setpoint_c

    def update_temperatures(self) -> bool:
        target_c = self.target_temp_c()
        is_heating = False
        for zone, temp_c in enumerate(self.zone_temps_c):
            zone_target_c = target_c + (15 if zone == self.too_hot_zone else 0)
            # Moves 5% closer to the target every second, so warming up and cooling down take a few minutes
            step_c = (zone_target_c - temp_c) * 0.05
            is_heating = is_heating or step_c > 0.5
            self.zone_temps_c[zone] = temp_c + step_c + random.uniform(-0.4, 0.4)
        return is_heating

    def tick(self) -> dict:
        now = time.monotonic()
        gap_range = BUSY_GAP_S if self.traffic != "quiet" else QUIET_GAP_S

        if not self.is_estop_pressed and now >= self.next_product_at and self.state != "standby":
            self.sensor_blocked_until = now + random.uniform(0.8, 2.0)
            self.last_product_at = now
            self.next_product_at = now + random.uniform(gap_range[0] * 4, gap_range[1] * 4)
            if self.traffic == "auto" and random.random() < 0.15:
                self.next_product_at = now + random.uniform(*QUIET_GAP_S) * 2

        if not self.is_estop_pressed and self.state != "standby":
            quiet_s = now - self.last_product_at
            if quiet_s >= self.settings["standby_after_s"]:
                self.state = "standby"
            elif quiet_s >= self.BAKE_TIME_S:
                self.state = "hot_idle"
            else:
                self.state = "baking"

        is_heating = self.update_temperatures()
        if self.is_estop_pressed:
            power_w = 0.0
        elif is_heating:
            power_w = wobble(self.POWER_W["heating"], 60)
        else:
            power_w = wobble(self.POWER_W[self.state], 40)

        current_a = power_w / (1.732 * self.VOLTAGE_V * self.POWER_FACTOR)
        message = self.base_message(
            self.state, power_w, wobble(self.VOLTAGE_V, 2), current_a, self.POWER_FACTOR, now < self.sensor_blocked_until
        )
        message["zone_temps_c"] = [round(temp_c, 1) for temp_c in self.zone_temps_c]
        message["setpoint_c"] = self.setpoint_c
        message["recipe"] = self.recipe
        return message
