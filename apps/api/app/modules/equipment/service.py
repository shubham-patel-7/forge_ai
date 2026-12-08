"""The user's equipment: availability states (ADR 0013) and "not accessible today"."""

from collections.abc import Iterable
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.time import local_today
from app.db.models import (
    NOW_STATES,
    Equipment,
    UserEquipment,
    UserEquipmentState,
    UserProfile,
    WorkoutSession,
)
from app.deps import get_owned_or_404
from app.errors import ApiError


async def ids_for(session: AsyncSession, ids: Iterable[UUID]) -> dict[UUID, str]:
    """Equipment id -> slug. Unknown ids are a 422."""
    wanted = set(ids)
    rows = await session.execute(
        select(Equipment.id, Equipment.slug).where(Equipment.id.in_(wanted))
    )
    found: dict[UUID, str] = {ident: slug for ident, slug in rows}
    if wanted - set(found):
        raise ApiError(422, "unknown_equipment", "Unknown equipment id.")
    return found


async def user_today(session: AsyncSession, user_id: UUID) -> date:
    tz = (
        await session.execute(select(UserProfile.timezone).where(UserProfile.user_id == user_id))
    ).scalar_one()
    return local_today(tz)


async def states(session: AsyncSession, user_id: UUID) -> dict[str, str]:
    """Equipment slug -> state, for everything the user listed."""
    rows = await session.execute(
        select(Equipment.slug, UserEquipment.state)
        .join(UserEquipment, UserEquipment.equipment_id == Equipment.id)
        .where(UserEquipment.user_id == user_id)
    )
    return {slug: state for slug, state in rows}


async def not_accessible(session: AsyncSession, user_id: UUID, day: date) -> set[str]:
    rows = await session.execute(
        select(Equipment.slug)
        .join(UserEquipmentState, UserEquipmentState.equipment_id == Equipment.id)
        .where(UserEquipmentState.user_id == user_id, UserEquipmentState.local_date == day)
    )
    return set(rows.scalars())


async def usable_now(
    session: AsyncSession, user_id: UUID, day: date, also_missing: Iterable[str] = ()
) -> tuple[frozenset[str], frozenset[str]]:
    """What can be used in a workout on `day`, and which of it is marked limited."""
    owned = await states(session, user_id)
    gone = await not_accessible(session, user_id, day) | set(also_missing)
    usable = frozenset(s for s, state in owned.items() if state in NOW_STATES and s not in gone)
    limited = frozenset(s for s in usable if owned[s] == "limited")
    return usable, limited


async def put_overrides(
    session: AsyncSession,
    user_id: UUID,
    day: date,
    workout_session_id: UUID | None,
    equipment_ids: list[UUID],
) -> list[UUID]:
    """Replace the day's "not accessible today" list."""
    today = await user_today(session, user_id)
    if abs(day - today) > timedelta(days=1):
        raise ApiError(422, "invalid_date", "Overrides are for today only.")
    if workout_session_id:
        await get_owned_or_404(session, WorkoutSession, workout_session_id, user_id)
    await ids_for(session, equipment_ids)
    await session.execute(
        delete(UserEquipmentState).where(
            UserEquipmentState.user_id == user_id, UserEquipmentState.local_date == day
        )
    )
    session.add_all(
        UserEquipmentState(
            user_id=user_id,
            equipment_id=ident,
            local_date=day,
            workout_session_id=workout_session_id,
        )
        for ident in dict.fromkeys(equipment_ids)
    )
    await session.commit()
    return list(dict.fromkeys(equipment_ids))
