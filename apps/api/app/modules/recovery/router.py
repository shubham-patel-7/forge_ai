"""Sleep, soreness, fatigue and readiness. Implemented in M9."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from app.common.schemas import ApiModel, Cursor, Limit, Page
from app.deps import current_user
from app.errors import planned

M = "M9"
router = APIRouter(prefix="/recovery", tags=["recovery"], dependencies=[Depends(current_user)])


class RecoveryLogInput(ApiModel):
    timezone: str
    sleep_hours: float | None = Field(default=None, ge=0, le=24)
    sleep_quality: int | None = Field(default=None, ge=1, le=5)
    soreness: int | None = Field(default=None, ge=1, le=5)
    fatigue: int | None = Field(default=None, ge=1, le=5)
    source: Literal["user_entered", "measured"] = "user_entered"


class RecoveryLog(RecoveryLogInput):
    local_date: date


class RecoverySummary(ApiModel):
    readiness: Literal["good", "moderate", "poor", "unknown"]
    suggestion: str | None = Field(
        description="Poor readiness trims sets and eases RIR; it never cancels the session"
    )
    avg_sleep_hours_7d: float | None
    short_sleep_flag: bool = Field(description="Recurring nights under the configured threshold")


@router.get("/logs", response_model=Page[RecoveryLog], summary="Recovery logs")
async def list_logs(cursor: Cursor = None, limit: Limit = 30) -> Page[RecoveryLog]:
    planned(M)


@router.put("/logs/{local_date}", response_model=RecoveryLog, summary="Upsert a day's recovery log")
async def put_log(local_date: date, body: RecoveryLogInput) -> RecoveryLog:
    planned(M)


@router.get("/summary", response_model=RecoverySummary, summary="Readiness for today")
async def summary() -> RecoverySummary:
    planned(M)
