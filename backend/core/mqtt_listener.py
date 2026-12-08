import asyncio
import os
import sqlite3
import traceback
from datetime import datetime, timezone

import aiomqtt
from fastapi import FastAPI

from core import ai_advice, alerts, data_quality
from core.config import MQTT_HOST, MQTT_USERNAME
from core.database import all_machines, db, machine_type_of, remember_machine, save_reading
from core.energy import is_repeat, step_energy_wh
from core.live import mark_offline, status_received
from core.machine_config import publish_all_configs, publish_machine_config
from core.models import read_status
from core.settings import get_machine_settings

# machine_id -> the type it was registered with
known_machines: dict[str, str] = {}

# Read by /health, so a problem that isn't about MQTT also shows up there
listener_health: dict[str, str | None] = {
    "last_saved_at": None,
    "last_error": None,
    "last_error_at": None,
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def remember_error(error: Exception) -> None:
    listener_health["last_error"] = f"{type(error).__name__}: {error}"
    listener_health["last_error_at"] = utc_now_iso()


def handle_online(topic: str, payload: bytes) -> None:
    machine_id = topic.split("/")[1]
    if payload.decode(errors="replace") == "offline":
        mark_offline(machine_id)


async def handle_status(client: aiomqtt.Client, topic: str, payload: bytes) -> None:
    status = read_status(topic, payload)
    if status is None:
        return

    registered_type = known_machines.get(status.machine_id)
    if registered_type is not None and registered_type != status.machine_type:
        data_quality.message_skipped(["machine_type does not match the registered type"])
        print(f"Skipped a message on {topic}: {status.machine_id} is a {registered_type}, "
              f"not a {status.machine_type}")
        return

    if is_repeat(status):
        data_quality.message_skipped(["repeated or out of order"])
        print(f"Skipped a message on {topic}: same time as or older than the last one")
        return
    data_quality.message_accepted()

    if registered_type is None:
        if remember_machine(status.machine_id, status.machine_type):
            await publish_machine_config(client, status.machine_id, status.machine_type)
        known_machines[status.machine_id] = machine_type_of(status.machine_id) or status.machine_type

    step_wh = step_energy_wh(status)
    await asyncio.to_thread(save_reading, status, step_wh)
    listener_health["last_saved_at"] = utc_now_iso()
    machine_settings = get_machine_settings(status.machine_id, status.machine_type)
    alerts.check_status(status, machine_settings)
    # Always sent, also when empty, so the dashboard drops old advice
    live_status = {**status.model_dump(mode="json"), "ai": ai_advice.advice_for(status, machine_settings)}
    status_received(live_status)
    print(f"{status.machine_id}: {status.state}, {status.power_w} W, +{step_wh:.4f} Wh")


async def handle_message(client: aiomqtt.Client, message: aiomqtt.Message) -> None:
    """One message that goes wrong (a locked database, a full SD card) must not stop the listener."""
    topic = str(message.topic)
    try:
        if message.topic.matches("factory/+/online"):
            handle_online(topic, message.payload)
        else:
            await handle_status(client, topic, message.payload)
    except aiomqtt.MqttError:
        raise
    except Exception as error:
        remember_error(error)
        if isinstance(error, sqlite3.Error) and db.in_transaction:
            db.rollback()
        print(f"Could not handle a message on {topic}: {error}")
        traceback.print_exc()


async def listen_to_machines(app: FastAPI) -> None:
    known_machines.update({machine["machine_id"]: machine["machine_type"] for machine in all_machines()})
    while True:
        try:
            async with aiomqtt.Client(
                hostname=MQTT_HOST,
                username=MQTT_USERNAME,
                password=os.environ["MQTT_PASSWORD"],
            ) as client:
                app.state.mqtt = client
                print("Connected to Mosquitto")
                await client.subscribe("factory/+/status")
                await client.subscribe("factory/+/online")
                await publish_all_configs(client)
                async for message in client.messages:
                    await handle_message(client, message)
        except aiomqtt.MqttError:
            app.state.mqtt = None
            print("No connection to Mosquitto, trying again in 3 seconds")
            await asyncio.sleep(3)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            app.state.mqtt = None
            remember_error(error)
            print(f"The MQTT listener stopped with an error, starting again in 3 seconds: {error}")
            traceback.print_exc()
            await asyncio.sleep(3)
