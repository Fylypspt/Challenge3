import aiomqtt
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from core.auth import current_user, manager_only
from core.commands import Command, audit_action, check_command, start_confirmation
from core.database import all_machines, machine_type_of, update_audit_result, write_audit_log
from core.live import latest_status, offline
from core.machine_config import publish_machine_config
from core.reports import live_products, local_day_bounds, local_today, machine_summary, recent_readings
from core.settings import allowed_machine_settings, get_machine_settings, save_machine_settings

router = APIRouter(prefix="/machines", tags=["Machines"])


class MachineSettingsUpdate(BaseModel):
    idle_after_s: int | None = Field(default=None, ge=1, le=3600)
    sleep_after_s: int | None = Field(default=None, ge=1, le=86400)
    max_starts_per_hour: int | None = Field(default=None, ge=1, le=60)
    jam_after_s: int | None = Field(default=None, ge=1, le=600)
    standby_after_s: int | None = Field(default=None, ge=60, le=86400)
    standby_temp_c: float | None = Field(default=None, ge=0, le=400)
    temp_alarm_margin_c: float | None = Field(default=None, gt=0, le=100)
    allow_sleep: int | None = Field(default=None, ge=0, le=1)
    pressure_alarm_bar: float | None = Field(default=None, gt=0, le=400)
    oil_temp_alarm_c: float | None = Field(default=None, gt=0, le=120)
    oil_level_min_pct: float | None = Field(default=None, ge=1, le=100)
    min_flow_l_min: float | None = Field(default=None, ge=1, le=1000)
    min_pressure_bar: float | None = Field(default=None, ge=0, le=16)
    max_pressure_bar: float | None = Field(default=None, gt=0, le=16)
    vibration_alarm_mm_s: float | None = Field(default=None, gt=0, le=50)
    dry_run_after_s: int | None = Field(default=None, ge=1, le=600)
    ai_advice_on: int | None = Field(default=None, ge=0, le=1)
    ai_min_confidence_pct: int | None = Field(default=None, ge=50, le=95)


def machine_type_or_404(machine_id: str) -> str:
    machine_type = machine_type_of(machine_id)
    if machine_type is None:
        raise HTTPException(status_code=404, detail="Unknown machine")
    return machine_type


@router.get("")
async def machines(user: dict = Depends(current_user)):
    return [
        {
            **machine,
            "is_offline": machine["machine_id"] in offline or machine["machine_id"] not in latest_status,
            "status": latest_status.get(machine["machine_id"]),
        }
        for machine in all_machines()
    ]


@router.get("/{machine_id}/today")
async def machine_today(machine_id: str, user: dict = Depends(current_user)):
    """Everything the detail page shows for today."""
    machine_type = machine_type_or_404(machine_id)
    start, end = local_day_bounds(local_today())
    status = latest_status.get(machine_id, {})
    details = {
        "machine_type": machine_type,
        **machine_summary(machine_id, start, end),
        **live_products(machine_id),
    }
    if machine_type == "furnace":
        details.update(
            {
                "zone_temps_c": status.get("zone_temps_c"),
                "setpoint_c": status.get("setpoint_c"),
                "recipe": status.get("recipe"),
            }
        )
    return details


@router.get("/{machine_id}/recent")
async def machine_recent(
    machine_id: str,
    minutes: int = Query(default=10, ge=1, le=60),
    user: dict = Depends(current_user),
):
    """Power and state of the last minutes, to draw the live chart when a page opens."""
    machine_type_or_404(machine_id)
    return recent_readings(machine_id, minutes)


@router.post("/{machine_id}/command")
async def send_command(
    machine_id: str,
    command: Command,
    request: Request,
    user: dict = Depends(current_user),
):
    try:
        check_command(machine_id, command, user)
    except HTTPException as error:
        if machine_type_of(machine_id) is not None:
            write_audit_log(user["username"], machine_id, audit_action(command), f"Blocked: {error.detail}")
        raise
    mqtt = request.app.state.mqtt
    if mqtt is None:
        raise HTTPException(status_code=503, detail="No connection to Mosquitto")

    audit_id = write_audit_log(user["username"], machine_id, audit_action(command), "Sent")
    try:
        await mqtt.publish(
            f"factory/{machine_id}/command",
            # The machine only needs the action
            payload=command.model_dump_json(include={"action"}),
            qos=1,
        )
    except aiomqtt.MqttError:
        update_audit_result(audit_id, "Failed to send")
        raise HTTPException(status_code=503, detail="No connection to Mosquitto")

    start_confirmation(audit_id, machine_id, command.action)
    return {"sent": True, "audit_id": audit_id}


@router.get("/{machine_id}/settings")
async def machine_settings(machine_id: str, user: dict = Depends(current_user)):
    machine_type = machine_type_or_404(machine_id)
    return get_machine_settings(machine_id, machine_type)


@router.put("/{machine_id}/settings")
async def change_machine_settings(
    machine_id: str,
    update: MachineSettingsUpdate,
    request: Request,
    user: dict = Depends(manager_only),
):
    machine_type = machine_type_or_404(machine_id)
    changes = update.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Nothing to change")

    not_allowed = set(changes) - allowed_machine_settings(machine_type)
    if not_allowed:
        names = ", ".join(sorted(not_allowed))
        raise HTTPException(status_code=422, detail=f"A {machine_type} has no setting {names}")

    new_settings = {**get_machine_settings(machine_id, machine_type), **changes}
    if machine_type == "conveyor" and new_settings["sleep_after_s"] <= new_settings["idle_after_s"]:
        raise HTTPException(status_code=422, detail="sleep_after_s must be longer than idle_after_s")

    save_machine_settings(machine_id, changes)
    for name, value in changes.items():
        write_audit_log(user["username"], machine_id, f"change {name} to {value}", "Saved")

    sent = False
    mqtt = request.app.state.mqtt
    if mqtt is not None:
        try:
            await publish_machine_config(mqtt, machine_id, machine_type)
            sent = True
        except aiomqtt.MqttError:
            pass
    return {"settings": get_machine_settings(machine_id, machine_type), "sent_to_machine": sent}
