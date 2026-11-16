import asyncio
import os

import aiomqtt
from fastapi import FastAPI

from models import read_status


async def listen_to_machines(app: FastAPI) -> None:
    while True:
        try:
            async with aiomqtt.Client(
                hostname="localhost",
                username="fastapi",
                password=os.environ["MQTT_PASSWORD"],
            ) as client:
                app.state.mqtt = client
                print("Connected to Mosquitto")
                await client.subscribe("factory/+/status")
                async for message in client.messages:
                    status = read_status(str(message.topic), message.payload)
                    if status is None:
                        continue
                    print(f"{status.machine_id}: {status.state}, {status.power_w} W")
        except aiomqtt.MqttError:
            app.state.mqtt = None
            print("No connection to Mosquitto, trying again in 3 seconds")
            await asyncio.sleep(3)
