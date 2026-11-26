import csv
import io
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse

from core import data_quality
from core.auth import current_user
from core.reports import expected_savings, history, today_totals

router = APIRouter(tags=["Reports"])

MAX_HISTORY_DAYS = 400


def checked_history(group: str, start: date, end: date, machine_id: str | None) -> list[dict]:
    if end < start:
        raise HTTPException(status_code=422, detail="end must be on or after start")
    if (end - start).days > MAX_HISTORY_DAYS:
        raise HTTPException(status_code=422, detail=f"Ask for at most {MAX_HISTORY_DAYS} days")
    return history(group, start, end, machine_id)


@router.get("/today")
async def today(user: dict = Depends(current_user)):
    return today_totals()


@router.get("/history")
async def history_json(
    start: date,
    end: date,
    group: Literal["hour", "day", "month"] = "day",
    machine_id: str | None = None,
    user: dict = Depends(current_user),
):
    """Energy, cost, CO2, waste and savings per hour, day or month. start and end are days, end included."""
    return checked_history(group, start, end, machine_id)


@router.get("/history.csv", response_class=PlainTextResponse)
async def history_csv(
    start: date,
    end: date,
    group: Literal["hour", "day", "month"] = "day",
    machine_id: str | None = None,
    user: dict = Depends(current_user),
):
    rows = checked_history(group, start, end, machine_id)
    output = io.StringIO()
    columns = ["period", "machine_id", "energy_kwh", "cost_eur", "co2_kg", "wasted_kwh",
               "saved_kwh", "saved_eur", "saved_co2_kg"]
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    filename = f"greenfactory-{start}-to-{end}.csv"
    return PlainTextResponse(
        output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/savings")
async def savings(user: dict = Depends(current_user)):
    """Expected savings per year, from the average of the last 7 full days."""
    return expected_savings()


@router.get("/data-quality")
async def data_quality_summary(user: dict = Depends(current_user)):
    """How many status messages were saved and how many were skipped, and why, since FastAPI started."""
    return data_quality.summary()
