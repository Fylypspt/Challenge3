import asyncio
from datetime import datetime, timezone

from config import OFFLINE_AFTER_S

listeners: set[asyncio.Queue] = set()
latest_status: dict[str, dict] = {}
last_received: dict[str, datetime] = {}
offline: set[str] = set()


def send_to_dashboards(data: dict) -> None:
    for queue in listeners:
        try:
            queue.put_nowait(data)
        except asyncio.QueueFull:
            pass  # this dashboard is too slow, it skips one update


def status_received(status: dict) -> None:
    machine_id = status["machine_id"]
    last_received[machine_id] = datetime.now(timezone.utc)
    offline.discard(machine_id)
    latest_status[machine_id] = status
    send_to_dashboards(status)


def mark_offline(machine_id: str) -> None:
    if machine_id in offline:
        return
    offline.add(machine_id)
    update = {"machine_id": machine_id, "state": "offline"}
    latest_status[machine_id] = {**latest_status.get(machine_id, {}), **update}
    send_to_dashboards(update)
    print(f"{machine_id}: offline")


async def watch_for_offline() -> None:
    while True:
        now = datetime.now(timezone.utc)
        for machine_id, seen in list(last_received.items()):
            if (now - seen).total_seconds() > OFFLINE_AFTER_S:
                mark_offline(machine_id)
        await asyncio.sleep(1)
