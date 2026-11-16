from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from core.alerts import list_alerts
from core.auth import current_user, manager_only
from core.database import audit_log_entries, write_audit_log
from core.settings import get_settings, save_settings

router = APIRouter(tags=["Settings, alerts and audit log"])


class SettingsUpdate(BaseModel):
    price_eur_per_kwh: float | None = Field(default=None, gt=0, le=5)
    co2_kg_per_kwh: float | None = Field(default=None, ge=0, le=2)


@router.get("/settings")
async def settings(user: dict = Depends(current_user)):
    return get_settings()


@router.put("/settings")
async def change_settings(update: SettingsUpdate, user: dict = Depends(manager_only)):
    changes = update.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Nothing to change")
    save_settings(changes)
    for name, value in changes.items():
        write_audit_log(user["username"], "all", f"change {name} to {value}", "Saved")
    return get_settings()


@router.get("/alerts")
async def alerts(
    open_only: bool = False,
    limit: int = Query(default=200, ge=1, le=1000),
    user: dict = Depends(current_user),
):
    return list_alerts(open_only, limit)


@router.get("/audit-log")
async def audit_log(
    limit: int = Query(default=100, ge=1, le=1000),
    user: dict = Depends(manager_only),
):
    return audit_log_entries(limit)
