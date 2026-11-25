from datetime import datetime

from core.config import MAX_GAP_S
from core.models import StatusMessage

last_ts: dict[str, datetime] = {}


def is_repeat(status: StatusMessage) -> bool:
    """True when this machine already sent a message with this time or a later one."""
    previous = last_ts.get(status.machine_id)
    return previous is not None and status.ts <= previous


def step_energy_wh(status: StatusMessage) -> float:
    previous = last_ts.get(status.machine_id)
    if previous is not None and status.ts <= previous:
        return 0.0

    last_ts[status.machine_id] = status.ts
    if previous is None:
        return 0.0

    dt_s = (status.ts - previous).total_seconds()
    if dt_s > MAX_GAP_S:
        return 0.0
    return status.power_w * dt_s / 3600
