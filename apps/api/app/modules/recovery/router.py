"""The daily readiness check: sleep, soreness, fatigue (science spec §4, ADR 0014)."""

import base64
from datetime import date, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.schemas import ApiModel, Cursor, Limit, Page
from app.common.time import local_today, zone
from app.db.models import RecoveryLog as Row
from app.deps import CurrentUser, SessionDep, current_user
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError
from app.modules.equipment.service import user_today
from app.modules.progression import service
from app.science import get_science_defaults
from app.sync import record_change

router = APIRouter(prefix="/recovery", tags=["recovery"], dependencies=[Depends(current_user)])
ScienceDep = Annotated[ScienceDefaults, Depends(get_science_defaults)]
FIELDS = ("timezone", "sleep_hours", "sleep_quality", "soreness", "fatigue", "source")


class RecoveryLogInput(ApiModel):
    timezone: str
    sleep_hours: float | None = Field(default=None, ge=0, le=24)
    sleep_quality: int | None = Field(default=None, ge=1, le=5)
    soreness: int | None = Field(default=None, ge=1, le=5)
    fatigue: int | None = Field(default=None, ge=1, le=5)
    source: Literal["user_entered", "measured"] = "user_entered"


class RecoveryLog(RecoveryLogInput):
    local_date: date
    readiness: Literal["good", "moderate", "poor", "unknown"]


class RecoverySummary(ApiModel):
    readiness: Literal["good", "moderate", "poor", "unknown"]
    suggestion: str | None = Field(
        description="Poor readiness trims sets and eases RIR; it never cancels the session"
    )
    avg_sleep_hours_7d: float | None
    short_sleep_flag: bool = Field(description="Recurring nights under the configured threshold")


def _out(row: Row, cfg: ScienceDefaults) -> RecoveryLog:
    return RecoveryLog(
        local_date=row.local_date,
        timezone=row.timezone,
        sleep_hours=float(row.sleep_hours) if row.sleep_hours is not None else None,
        sleep_quality=row.sleep_quality,
        soreness=row.soreness,
        fatigue=row.fatigue,
        source=row.source,
        readiness=service.state_of(row, cfg),
    )


@router.get("/logs", response_model=Page[RecoveryLog], summary="Recovery logs, newest first")
async def list_logs(
    ctx: CurrentUser, session: SessionDep, cfg: ScienceDep, cursor: Cursor = None, limit: Limit = 30
) -> Page[RecoveryLog]:
    stmt = select(Row).where(Row.user_id == ctx.user_id)
    if cursor:
        try:
            before = date.fromisoformat(base64.urlsafe_b64decode(cursor.encode()).decode())
        except ValueError:
            raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None
        stmt = stmt.where(Row.local_date < before)
    rows = list(
        (await session.execute(stmt.order_by(Row.local_date.desc()).limit(limit + 1))).scalars()
    )
    nxt = None
    if len(rows) > limit:
        nxt = base64.urlsafe_b64encode(rows[limit - 1].local_date.isoformat().encode()).decode()
    return Page[RecoveryLog](items=[_out(r, cfg) for r in rows[:limit]], next_cursor=nxt)


@router.put(
    "/logs/{local_date}",
    response_model=RecoveryLog,
    summary="Save a day's readiness check",
    description="Today only (one day of slack either side for timezones). Saving again replaces "
    "the day's answers. Poor readiness lowers today's targets when the workout starts.",
)
async def put_log(
    local_date: date,
    body: RecoveryLogInput,
    ctx: CurrentUser,
    session: SessionDep,
    cfg: ScienceDep,
) -> RecoveryLog:
    zone(body.timezone)
    service.check_day(local_date, local_today(body.timezone))
    values = body.model_dump(include=set(FIELDS))
    await session.execute(
        insert(Row)
        .values(user_id=ctx.user_id, local_date=local_date, **values)
        .on_conflict_do_update(constraint="uq_recovery_logs_user_date", set_=values)
    )
    record_change(session, ctx.user_id, "recovery_log", None, local_date)
    await session.commit()
    row = await session.scalar(
        select(Row).where(Row.user_id == ctx.user_id, Row.local_date == local_date)
    )
    assert row is not None
    await session.refresh(row)
    return _out(row, cfg)


@router.get("/summary", response_model=RecoverySummary, summary="Readiness for today")
async def summary(ctx: CurrentUser, session: SessionDep, cfg: ScienceDep) -> RecoverySummary:
    return await summary_for(session, ctx.user_id, cfg)


async def summary_for(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults
) -> RecoverySummary:
    """Today's readiness and the last 7 days of sleep. The coach reads it too."""
    today = await user_today(session, user_id)
    rows = list(
        (
            await session.execute(
                select(Row).where(
                    Row.user_id == user_id,
                    Row.local_date > today - timedelta(days=7),
                    Row.local_date <= today,
                )
            )
        ).scalars()
    )
    state = service.state_of(next((r for r in rows if r.local_date == today), None), cfg)
    sleeps = [float(r.sleep_hours) for r in rows if r.sleep_hours is not None]
    short = sum(s < cfg.prog("readiness_poor_sleep_h") for s in sleeps)
    return RecoverySummary(
        readiness=state,
        suggestion=(
            "Lower readiness today: fewer sets and an easier effort target. Train if you feel ok."
            if state == "poor"
            else None
        ),
        avg_sleep_hours_7d=round(sum(sleeps) / len(sleeps), 1) if sleeps else None,
        short_sleep_flag=short >= cfg.prog("readiness_short_sleep_nights"),
    )
