import json

import aiomqtt

from core.config import PI_ONLY_MACHINE_SETTINGS
from core.database import all_machines
from core.settings import get_machine_settings


def config_topic(machine_id: str) -> str:
    return f"factory/{machine_id}/config"


def settings_for_machine(machine_id: str, machine_type: str) -> dict[str, float]:
    settings = get_machine_settings(machine_id, machine_type)
    return {name: value for name, value in settings.items() if name not in PI_ONLY_MACHINE_SETTINGS}


async def publish_machine_config(client: aiomqtt.Client, machine_id: str, machine_type: str) -> None:
    # Retained, so an ESP32 that connects later still gets its settings right away
    await client.publish(
        config_topic(machine_id),
        payload=json.dumps(settings_for_machine(machine_id, machine_type)),
        qos=1,
        retain=True,
    )


async def publish_all_configs(client: aiomqtt.Client) -> None:
    for machine in all_machines():
        await publish_machine_config(client, machine["machine_id"], machine["machine_type"])
