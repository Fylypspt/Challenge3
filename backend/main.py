import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from core.alerts import load_open_alerts
from core.cleanup import clean_up_every_night
from core.config import DASHBOARD_DIR, STATIC_DIR
from core.database import create_tables
from core.live import watch_for_offline
from core.mqtt_listener import listen_to_machines
from routes import account, admin, machines, reports, stream


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    load_open_alerts()
    app.state.mqtt = None
    tasks = [
        asyncio.create_task(listen_to_machines(app)),
        asyncio.create_task(watch_for_offline()),
        asyncio.create_task(clean_up_every_night()),
    ]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="Green Factory", lifespan=lifespan)


@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "ok", "mqtt_connected": app.state.mqtt is not None}


app.include_router(account.router)
app.include_router(stream.router)
app.include_router(machines.router)
app.include_router(reports.router)
app.include_router(admin.router)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# On the Raspberry Pi FastAPI also serves the built dashboard. While developing, Vite does that.
# Mounted last, so the routes above always win.
if DASHBOARD_DIR.is_dir():
    app.mount("/", StaticFiles(directory=DASHBOARD_DIR, html=True), name="dashboard")
