import asyncio
from contextlib import asynccontextmanager

import aiomqtt
from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.sse import EventSourceResponse
from fastapi.staticfiles import StaticFiles

from auth import LoginForm, current_user, log_in, log_out, manager_only
from commands import Command, check_command, start_confirmation
from database import (
    PROJECT_DIR,
    audit_log_entries,
    create_tables,
    today_totals,
    update_audit_result,
    write_audit_log,
)
from live import latest_status, listeners, watch_for_offline
from mqtt_listener import listen_to_machines


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    app.state.mqtt = None
    tasks = [
        asyncio.create_task(listen_to_machines(app)),
        asyncio.create_task(watch_for_offline()),
    ]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health_check():
    return {"status": "ok", "mqtt_connected": app.state.mqtt is not None}


@app.post("/login")
async def login(form: LoginForm, response: Response):
    return log_in(form, response)


@app.post("/logout")
async def logout(response: Response):
    log_out(response)
    return {"logged_out": True}


@app.get("/me")
async def me(user: dict = Depends(current_user)):
    return user


@app.get("/today")
async def today(user: dict = Depends(current_user)):
    return today_totals()


@app.get("/stream", response_class=EventSourceResponse)
async def stream(user: dict = Depends(current_user)):
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    listeners.add(queue)
    try:
        for status in list(latest_status.values()):
            yield status
        while True:
            yield await queue.get()
    finally:
        listeners.discard(queue)


@app.post("/machines/{machine_id}/command")
async def send_command(machine_id: str, command: Command, user: dict = Depends(current_user)):
    check_command(machine_id, command, user)
    mqtt = app.state.mqtt
    if mqtt is None:
        raise HTTPException(status_code=503, detail="No connection to Mosquitto")

    audit_id = write_audit_log(user["username"], machine_id, command.action, "Sent")
    try:
        await mqtt.publish(
            f"factory/{machine_id}/command",
            payload=command.model_dump_json(),
            qos=1,
        )
    except aiomqtt.MqttError:
        update_audit_result(audit_id, "Failed to send")
        raise HTTPException(status_code=503, detail="No connection to Mosquitto")

    start_confirmation(audit_id, machine_id, command.action)
    return {"sent": True, "audit_id": audit_id}


@app.get("/audit-log")
async def audit_log(user: dict = Depends(manager_only)):
    return audit_log_entries()


app.mount("/static", StaticFiles(directory=PROJECT_DIR / "static"), name="static")
