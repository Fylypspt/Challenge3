import asyncio
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel

from core.config import CONFIRM_AFTER_S, SLEEP_STATES
from core.database import machine_type_of, update_audit_result
from core.live import latest_status, offline
from core.reports import starts_in_last_hour
from core.settings import get_machine_settings

ALLOWED_ROLES = {
    "sleep": {"operator", "manager"},
    "wake": {"operator", "manager"},
}

waiting_for_confirmation: set[asyncio.Task] = set()


class Command(BaseModel):
    action: Literal["sleep", "wake"]
    # Set by the dashboard when the sleep button was pressed while the AI advised it. Only for the audit log.
    source: Literal["ai_advice"] | None = None


def audit_action(command: Command) -> str:
    if command.action == "sleep" and command.source == "ai_advice":
        return "sleep via AI advice"
    return command.action



def check_command(machine_id: str, command: Command, user: dict) -> None:
    if machine_id not in latest_status:
        raise HTTPException(status_code=404, detail="Unknown machine")
    if user["role"] not in ALLOWED_ROLES[command.action]:
        raise HTTPException(status_code=403, detail="Your role can't do this")
    if machine_id in offline:
        raise HTTPException(status_code=409, detail="The machine is offline")
    if latest_status[machine_id].get("is_estop_pressed"):
        raise HTTPException(status_code=409, detail="The emergency stop is pressed")
    machine_type = machine_type_of(machine_id)
    if command.action == "sleep" and machine_type == "conveyor":
        check_starts_left(machine_id)
    if command.action == "sleep" and machine_type in {"hydraulic_press", "water_pump"}:
        settings = get_machine_settings(machine_id, machine_type)
        if not settings.get("allow_sleep", 0):
            raise HTTPException(
                status_code=409,
                detail="Sleep is disabled until the machine dependencies and safety interlocks are verified by OT staff",
            )
        if machine_type == "hydraulic_press" and latest_status[machine_id].get("state") == "pressing":
            raise HTTPException(status_code=409, detail="A hydraulic press cannot be put to sleep during a press cycle")
        check_starts_left_for_machine(machine_id, machine_type)


def check_starts_left_for_machine(machine_id: str, machine_type: str) -> None:
    max_starts = get_machine_settings(machine_id, machine_type)["max_starts_per_hour"]
    if starts_in_last_hour(machine_id) >= max_starts:
        raise HTTPException(status_code=409, detail=f"The machine already started {max_starts} times in the last hour")


def check_starts_left(machine_id: str) -> None:
    """A belt that sleeps has to start again later. When the limit is used up it stays idle, to protect the motor."""
    max_starts = get_machine_settings(machine_id, "conveyor")["max_starts_per_hour"]
    if starts_in_last_hour(machine_id) >= max_starts:
        raise HTTPException(
            status_code=409,
            detail=f"The belt already started {max_starts} times in the last hour, so it stays idle to protect the motor",
        )


def is_confirmed(machine_id: str, action: str) -> bool:
    state = latest_status.get(machine_id, {}).get("state")
    if action == "sleep":
        return state in SLEEP_STATES
    return state is not None and state not in SLEEP_STATES and state != "offline"


async def confirm_later(audit_id: int, machine_id: str, action: str) -> None:
    for _ in range(CONFIRM_AFTER_S * 2):
        await asyncio.sleep(0.5)
        if is_confirmed(machine_id, action):
            update_audit_result(audit_id, "Confirmed")
            return
    update_audit_result(audit_id, f"Not confirmed after {CONFIRM_AFTER_S} s")


def start_confirmation(audit_id: int, machine_id: str, action: str) -> None:
    task = asyncio.create_task(confirm_later(audit_id, machine_id, action))
    waiting_for_confirmation.add(task)
    task.add_done_callback(waiting_for_confirmation.discard)
