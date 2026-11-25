import asyncio
import os

import aiomqtt
from fastapi import FastAPI

from core import alerts, data_quality
from core.config import MQTT_HOST, MQTT_USERNAME
from core.database import all_machines, remember_machine, save_reading
from core.energy import is_repeat, step_energy_wh
from core.live import mark_offline, status_received
from core.machine_config import publish_all_configs, publish_machine_config
from core.models import read_status
from core.settings import get_machine_settings

known_machines: set[str] = set()


def handle_online(topic: str, payload: bytes) -> None:
    machine_id = topic.split("/")[1]
    if payload.decode(errors="replace") == "offline":
        mark_offline(machine_id)


async def handle_status(client: aiomqtt.Client, topic: str, payload: bytes) -> None:
    status = read_status(topic, payload)
    if status is None:
        return
    if is_repeat(status):
        data_quality.message_skipped(["repeated or out of order"])
        print(f"Skipped a message on {topic}: same time as or older than the last one")
        return
    data_quality.message_accepted()

    if status.machine_id not in known_machines:
        known_machines.add(status.machine_id)
        if remember_machine(status.machine_id, status.machine_type):
            await publish_machine_config(client, status.machine_id, status.machine_type)

    step_wh = step_energy_wh(status)
    save_reading(status, step_wh)
    alerts.check_status(status, get_machine_settings(status.machine_id, status.machine_type))
    status_received(status.model_dump(mode="json"))
    print(f"{status.machine_id}: {status.state}, {status.power_w} W, +{step_wh:.4f} Wh")


async def listen_to_machines(app: FastAPI) -> None:
    known_machines.update(machine["machine_id"] for machine in all_machines())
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
                    topic = str(message.topic)
                    if message.topic.matches("factory/+/online"):
                        handle_online(topic, message.payload)
                    else:
                        await handle_status(client, topic, message.payload)
        except aiomqtt.MqttError:
            app.state.mqtt = None
            print("No connection to Mosquitto, trying again in 3 seconds")
            await asyncio.sleep(3)
