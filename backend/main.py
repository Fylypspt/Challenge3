import asyncio
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from core import ai_advice
from core.alerts import load_open_alerts
from core.cleanup import clean_up_every_night
from core.config import DASHBOARD_DIR
from core.database import create_tables
from core.live import watch_for_offline
from core.mqtt_listener import listen_to_machines, listener_health
from routes import account, admin, machines, reports, stream


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    load_open_alerts()
    app.state.mqtt = None
    tasks = [
        asyncio.create_task(asyncio.to_thread(ai_advice.load_model)),
        asyncio.create_task(listen_to_machines(app)),
        asyncio.create_task(watch_for_offline()),
        asyncio.create_task(clean_up_every_night()),
    ]
    yield
    for task in tasks:
        task.cancel()


# The API docs at /docs are only for developing. Start with SHOW_API_DOCS=1 to see them.
show_docs = os.environ.get("SHOW_API_DOCS") == "1"
app = FastAPI(
    title="Green Factory",
    lifespan=lifespan,
    docs_url="/docs" if show_docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if show_docs else None,
)


@app.get("/health", tags=["Health"])
async def health_check():
    """503 when something is wrong, so a check from outside notices it."""
    now = datetime.now(timezone.utc)
    mqtt_connected = app.state.mqtt is not None
    last_error_at = listener_health["last_error_at"]
    last_saved_at = listener_health["last_saved_at"]
    seconds_since_message = (
        round((now - datetime.fromisoformat(last_saved_at)).total_seconds()) if last_saved_at else None
    )

    problems = []
    if not mqtt_connected:
        problems.append("No connection to Mosquitto")
    if last_error_at and (last_saved_at is None or last_saved_at <= last_error_at):
        problems.append(f"Error in the MQTT listener, no message saved since: {listener_health['last_error']}")
    # No machine data is not a problem by itself: on a closed day all machines are off.
    # That case shows as offline alerts on the dashboard.

    # Public health output deliberately reveals no machine, broker, filesystem or exception details.
    body = {"status": "problem" if problems else "ok"}
    return JSONResponse(body, status_code=503 if problems else 200)


def allowed_origins(request: Request) -> set[str]:
    """The address the dashboard itself is opened on, plus the extra ones in APP_ORIGINS (for example Vite).
    nginx passes the Host header on, so this works for every name of the Pi without extra settings."""
    host = request.headers.get("host", "")
    own = {f"http://{host}", f"https://{host}"} if host else set()
    extra = {item.strip().rstrip("/") for item in os.environ.get("APP_ORIGINS", "").split(",") if item.strip()}
    return own | extra


@app.middleware("http")
async def enforce_same_origin_for_writes(request: Request, call_next):
    """Blocks writes that come from another website (CSRF). Browsers send Origin with every
    POST, PUT, PATCH and DELETE, so a request without it or from a strange origin is refused."""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin", "").rstrip("/")
        if origin not in allowed_origins(request):
            return JSONResponse({"detail": "Request origin is not allowed"}, status_code=403)
    return await call_next(request)


SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), usb=(), serial=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    skip_csp = request.url.path in {"/docs", "/openapi.json"}
    for name, value in SECURITY_HEADERS.items():
        if not (skip_csp and name == "Content-Security-Policy"):
            response.headers.setdefault(name, value)
    return response


app.include_router(account.router)
app.include_router(stream.router)
app.include_router(machines.router)
app.include_router(reports.router)
app.include_router(admin.router)

# On the Raspberry Pi FastAPI also serves the built dashboard. While developing, Vite does that.
# Mounted last, so the routes above always win.
if DASHBOARD_DIR.is_dir():
    app.mount("/", StaticFiles(directory=DASHBOARD_DIR, html=True), name="dashboard")
