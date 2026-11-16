import asyncio

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse

from core.alerts import alert_by_id, alert_event, open_alerts
from core.auth import current_user
from core.broadcast import listeners
from core.live import latest_status

router = APIRouter(tags=["Live"])


@router.get("/stream", response_class=EventSourceResponse)
async def stream(user: dict = Depends(current_user)):
    """Live data. Normal events are machine statuses, events called "alert" are alerts."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    listeners.add(queue)
    try:
        for status in list(latest_status.values()):
            yield status
        for alert_id in list(open_alerts.values()):
            yield alert_event(alert_by_id(alert_id))
        while True:
            yield await queue.get()
    finally:
        listeners.discard(queue)
