"""Weigh-ins. Built in M1 because BMI, BMR and TDEE need body weight; the trend, targets
and everything else in this module arrive in M6 and M7."""

import base64
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.ids import uuid7
from app.common.time import local_today
from app.db.models import WeightLog
from app.errors import ApiError, not_found
from app.modules.nutrition.schemas import WeightLogInput


async def latest_weight(session: AsyncSession, user_id: UUID) -> WeightLog | None:
    """The most recent weigh-in. Other modules read body weight through this function."""
    result = await session.execute(
        select(WeightLog)
        .where(WeightLog.user_id == user_id)
        .order_by(WeightLog.local_date.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def upsert_weight(session: AsyncSession, user_id: UUID, body: WeightLogInput) -> WeightLog:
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
            # A changed weight invalidates the stored trend; M6 recomputes it.
            set_={**values, "trend_weight_kg": None, "trend_formula_version": None},
        )
        .returning(WeightLog)
    )
    try:
        row = (await session.execute(stmt)).scalar_one()
    except IntegrityError:
        await session.rollback()
        raise ApiError(409, "id_conflict", "That id is already in use.") from None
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


async def delete_weight(session: AsyncSession, user_id: UUID, local_date: date) -> None:
    result = await session.execute(
        delete(WeightLog)
        .where(WeightLog.user_id == user_id, WeightLog.local_date == local_date)
        .returning(WeightLog.id)
    )
    if result.scalar_one_or_none() is None:
        not_found()
    await session.commit()
