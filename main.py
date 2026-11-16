import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.sse import EventSourceResponse
from fastapi.staticfiles import StaticFiles

from database import PROJECT_DIR, create_tables, today_totals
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


@app.get("/today")
async def today():
    return today_totals()


@app.get("/stream", response_class=EventSourceResponse)
async def stream():
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    listeners.add(queue)
    try:
        for status in list(latest_status.values()):
            yield status
        while True:
            yield await queue.get()
    finally:
        listeners.discard(queue)


app.mount("/static", StaticFiles(directory=PROJECT_DIR / "static"), name="static")
