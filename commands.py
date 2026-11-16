import asyncio
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel

from config import CONFIRM_AFTER_S
from database import update_audit_result
from live import latest_status, offline

ALLOWED_ROLES = {
    "sleep": {"operator", "manager"},
    "wake": {"operator", "manager"},
}
SLEEP_STATES = {"eco_sleep", "standby"}

waiting_for_confirmation: set[asyncio.Task] = set()


class Command(BaseModel):
    action: Literal["sleep", "wake"]


def check_command(machine_id: str, command: Command, user: dict) -> None:
    if machine_id not in latest_status:
        raise HTTPException(status_code=404, detail="Unknown machine")
    if user["role"] not in ALLOWED_ROLES[command.action]:
        raise HTTPException(status_code=403, detail="Your role can't do this")
    if machine_id in offline:
        raise HTTPException(status_code=409, detail="The machine is offline")
    if latest_status[machine_id].get("is_estop_pressed"):
        raise HTTPException(status_code=409, detail="The emergency stop is pressed")


def is_confirmed(machine_id: str, action: str) -> bool:
    state = latest_status.get(machine_id, {}).get("state")
    if action == "sleep":
        return state in SLEEP_STATES
    return state is not None and state not in SLEEP_STATES and state != "offline"


async def confirm_later(audit_id: int, machine_id: str, action: str) -> None:
    checks = CONFIRM_AFTER_S * 2
    for _ in range(checks):
        await asyncio.sleep(0.5)
        if is_confirmed(machine_id, action):
            update_audit_result(audit_id, "Confirmed")
            return
    update_audit_result(audit_id, f"Not confirmed after {CONFIRM_AFTER_S} s")


def start_confirmation(audit_id: int, machine_id: str, action: str) -> None:
    task = asyncio.create_task(confirm_later(audit_id, machine_id, action))
    waiting_for_confirmation.add(task)
    task.add_done_callback(waiting_for_confirmation.discard)
