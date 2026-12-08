"""Weigh-ins and the smoothed trend weight (M1, trend in M6)."""

import base64
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.ids import uuid7
from app.common.time import local_today
from app.db.models import WeightLog
from app.domain import maintenance as mt
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError, not_found
from app.modules.nutrition.schemas import WeightLogInput
from app.sync import record_change


async def latest_weight(session: AsyncSession, user_id: UUID) -> WeightLog | None:
    """The most recent weigh-in. Other modules read body weight through this function."""
    result = await session.execute(
        select(WeightLog)
        .where(WeightLog.user_id == user_id)
        .order_by(WeightLog.local_date.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _retrend(session: AsyncSession, user_id: UUID, cfg: ScienceDefaults) -> None:
    """Recompute the user's whole trend: an edit to an old weigh-in changes every later point.
    The first weigh-in gets no trend, because one reading is not a trend (rule 16)."""
    # shortcut: rewrites every row per write; fine for daily weigh-ins, batch it if imports land.
    rows = (
        await session.execute(
            select(WeightLog.id, WeightLog.local_date, WeightLog.weight_kg).where(
                WeightLog.user_id == user_id
            )
        )
    ).all()
    ids = {r.local_date: r.id for r in rows}
    points = mt.trend([(r.local_date, float(r.weight_kg)) for r in rows], cfg)
    for i, (day, value) in enumerate(points):
        await session.execute(
            update(WeightLog)
            .where(WeightLog.id == ids[day])
            .values(
                trend_weight_kg=round(value, 2) if i else None,
                trend_formula_version=":".join(mt.TREND_FORMULA) if i else None,
            )
        )


async def upsert_weight(
    session: AsyncSession, user_id: UUID, body: WeightLogInput, cfg: ScienceDefaults
) -> WeightLog:
    """One weigh-in per local day. Repeating a day replaces it, so retries are harmless."""
    if body.local_date > local_today(body.timezone) + timedelta(days=1):
        raise ApiError(422, "date_in_future", "A weigh-in cannot be dated in the future.")
    values = {
        "local_date": body.local_date,
        "timezone": body.timezone,
        "weight_kg": body.weight_kg,
        "source": body.source,
        "day_flag": body.day_flag,
    }
    stmt = (
        insert(WeightLog)
        .values(id=body.id or uuid7(), user_id=user_id, **values)
        .on_conflict_do_update(
            index_elements=["user_id", "local_date"],
            set_=values,
        )
        .returning(WeightLog)
    )
    try:
        row = (await session.execute(stmt)).scalar_one()
    except IntegrityError:
        await session.rollback()
        raise ApiError(409, "id_conflict", "That id is already in use.") from None
    record_change(session, user_id, "weight_log", row.id, row.local_date)
    await _retrend(session, user_id, cfg)
    await session.commit()
    await session.refresh(row)
    return row


def _encode(day: date) -> str:
    return base64.urlsafe_b64encode(day.isoformat().encode()).decode()


def _decode(cursor: str) -> date:
    try:
        return date.fromisoformat(base64.urlsafe_b64decode(cursor.encode()).decode())
    except ValueError:
        raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None


async def list_weights(
    session: AsyncSession,
    user_id: UUID,
    *,
    from_date: date | None,
    to_date: date | None,
    cursor: str | None,
    limit: int,
) -> tuple[list[WeightLog], str | None]:
    stmt = select(WeightLog).where(WeightLog.user_id == user_id)
    if from_date is not None:
        stmt = stmt.where(WeightLog.local_date >= from_date)
    if to_date is not None:
        stmt = stmt.where(WeightLog.local_date <= to_date)
    if cursor is not None:
        stmt = stmt.where(WeightLog.local_date < _decode(cursor))
    rows = list(
        (
            await session.execute(stmt.order_by(WeightLog.local_date.desc()).limit(limit + 1))
        ).scalars()
    )
    if len(rows) > limit:
        return rows[:limit], _encode(rows[limit - 1].local_date)
    return rows, None


async def delete_weight(
    session: AsyncSession, user_id: UUID, local_date: date, cfg: ScienceDefaults
) -> None:
    result = await session.execute(
        delete(WeightLog)
        .where(WeightLog.user_id == user_id, WeightLog.local_date == local_date)
        .returning(WeightLog.id)
    )
    if (deleted := result.scalar_one_or_none()) is None:
        not_found()
    record_change(session, user_id, "weight_log", deleted, local_date)
    await _retrend(session, user_id, cfg)
    await session.commit()
