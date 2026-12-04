from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator, model_validator

from core import data_quality
from core.config import (
    MACHINE_STATES, MAX_CLOCK_AHEAD_S, MAX_MESSAGE_AGE_S, MAX_POWER_W,
    NOMINAL_VOLTAGE_V, VOLTAGE_TOLERANCE, ZONE_TEMP_RANGE_C,
)


class StatusMessage(BaseModel):
    # Reject NaN and infinity; they would break every sum in the reports.
    model_config = ConfigDict(allow_inf_nan=False)

    machine_id: str = Field(pattern=r"^[a-z0-9_]{1,32}$")
    machine_type: Literal["conveyor", "furnace", "hydraulic_press", "water_pump"]
    ts: datetime
    state: str
    power_w: float = Field(ge=0)
    voltage_v: float = Field(ge=0)
    current_a: float = Field(ge=0)
    power_factor: float = Field(ge=0, le=1)
    is_product_detected: bool
    is_estop_pressed: bool
    belt_speed_pct: int | None = Field(default=None, ge=0, le=100)
    zone_temps_c: list[float] | None = Field(default=None, min_length=1, max_length=10)
    setpoint_c: float | None = Field(default=None, ge=0, le=400)
    recipe: str | None = Field(default=None, max_length=50)

    # Hydraulic press / water pump process telemetry. These are read-only measurements.
    pressure_bar: float | None = Field(default=None, ge=0, le=400)
    oil_temp_c: float | None = Field(default=None, ge=0, le=120)
    oil_level_pct: float | None = Field(default=None, ge=0, le=100)
    flow_l_min: float | None = Field(default=None, ge=0, le=1000)
    vibration_mm_s: float | None = Field(default=None, ge=0, le=50)

    @field_validator("ts")
    @classmethod
    def ts_in_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        value = value.astimezone(timezone.utc)
        now = datetime.now(timezone.utc)
        if value > now + timedelta(seconds=MAX_CLOCK_AHEAD_S):
            raise ValueError("is in the future, check the clock of the machine")
        if value < now - timedelta(seconds=MAX_MESSAGE_AGE_S):
            raise ValueError("is too old to be live data")
        return value

    @field_validator("state")
    @classmethod
    def known_state(cls, value: str, info: ValidationInfo) -> str:
        machine_type = info.data.get("machine_type")
        if machine_type and value not in MACHINE_STATES[machine_type]:
            allowed = ", ".join(sorted(MACHINE_STATES[machine_type]))
            raise ValueError(f"'{value}' is not a {machine_type} state ({allowed})")
        return value

    @field_validator("power_w")
    @classmethod
    def realistic_power(cls, value: float, info: ValidationInfo) -> float:
        machine_type = info.data.get("machine_type")
        if machine_type and value > MAX_POWER_W[machine_type]:
            raise ValueError(f"{value} W is more than a {machine_type} can use ({MAX_POWER_W[machine_type]:.0f} W)")
        return value

    @field_validator("voltage_v")
    @classmethod
    def realistic_voltage(cls, value: float, info: ValidationInfo) -> float:
        machine_type = info.data.get("machine_type")
        if machine_type:
            nominal = NOMINAL_VOLTAGE_V[machine_type]
            low, high = nominal * (1 - VOLTAGE_TOLERANCE), nominal * (1 + VOLTAGE_TOLERANCE)
            if not low <= value <= high:
                raise ValueError(f"{value} V is outside {low:.1f} to {high:.1f} V")
        return value

    @field_validator("zone_temps_c")
    @classmethod
    def realistic_temperatures(cls, value: list[float] | None) -> list[float] | None:
        if value is not None:
            low, high = ZONE_TEMP_RANGE_C
            for temp_c in value:
                if not low <= temp_c <= high:
                    raise ValueError(f"{temp_c} °C is outside {low:.0f} to {high:.0f} °C")
        return value

    @model_validator(mode="after")
    def required_process_values(self):
        awake = self.state not in {"eco_sleep", "standby"}
        if self.machine_type == "water_pump" and self.pressure_bar is not None and self.pressure_bar > 16:
            raise ValueError("water-pump discharge pressure must be within 0 to 16 bar")
        if not awake:
            return self
        required = {
            "hydraulic_press": ("pressure_bar", "oil_temp_c", "oil_level_pct"),
            "water_pump": ("flow_l_min", "pressure_bar"),
        }.get(self.machine_type, ())
        missing = [name for name in required if getattr(self, name) is None]
        if missing:
            raise ValueError(f"missing required process reading(s): {', '.join(missing)}")
        return self


def read_status(topic: str, payload: bytes) -> StatusMessage | None:
    try:
        status = StatusMessage.model_validate_json(payload)
    except ValidationError as error:
        reasons = [str(problem["loc"][0]) if problem["loc"] else "not valid JSON" for problem in error.errors()]
        data_quality.message_skipped(reasons)
        problems = ", ".join(
            f"{'.'.join(str(part) for part in problem['loc']) or 'message'}: {problem['msg']}"
            for problem in error.errors()
        )
        print(f"Skipped a wrong message on {topic} ({problems})")
        return None

    parts = topic.split("/")
    if len(parts) != 3 or parts[0] != "factory" or parts[2] != "status":
        data_quality.message_skipped(["invalid status topic"])
        print(f"Skipped a message on invalid topic {topic}")
        return None
    if status.machine_id != parts[1]:
        data_quality.message_skipped(["machine_id does not match topic"])
        print(f"Skipped a message on {topic}: machine_id says {status.machine_id}")
        return None
    return status
