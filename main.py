import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from database import create_tables, today_totals
from mqtt_listener import listen_to_machines


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    app.state.mqtt = None
    task = asyncio.create_task(listen_to_machines(app))
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health_check():
    return {"status": "ok", "mqtt_connected": app.state.mqtt is not None}


@app.get("/today")
async def today():
    return today_totals()
