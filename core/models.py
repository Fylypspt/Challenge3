from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator


class StatusMessage(BaseModel):
    machine_id: str
    machine_type: Literal["conveyor", "furnace"]
    ts: datetime
    state: str
    power_w: float = Field(ge=0)
    voltage_v: float = Field(ge=0)
    current_a: float = Field(ge=0)
    power_factor: float = Field(ge=0, le=1)
    is_product_detected: bool
    is_estop_pressed: bool
    belt_speed_pct: int | None = Field(default=None, ge=0, le=100)
    zone_temps_c: list[float] | None = None
    setpoint_c: float | None = None
    recipe: str | None = None

    @field_validator("ts")
    @classmethod
    def ts_in_utc(cls, value: datetime) -> datetime:
        # Every time is saved in UTC, so sorting and comparing always works
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def read_status(topic: str, payload: bytes) -> StatusMessage | None:
    try:
        status = StatusMessage.model_validate_json(payload)
    except ValidationError as error:
        problems = ", ".join(
            f"{'.'.join(str(part) for part in problem['loc']) or 'message'}: {problem['msg']}"
            for problem in error.errors()
        )
        print(f"Skipped a wrong message on {topic} ({problems})")
        return None

    topic_machine_id = topic.split("/")[1]
    if status.machine_id != topic_machine_id:
        print(f"Skipped a message on {topic}: machine_id says {status.machine_id}")
        return None

    return status
