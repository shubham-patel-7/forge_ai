"""Change feed for other devices (ADR 0017): writes record a reference, devices pull and refetch."""

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.ids import uuid7
from app.db.models import SyncChange


def record_change(
    session: AsyncSession,
    user_id: UUID,
    resource: str,
    resource_id: UUID | None = None,
    local_date: date | None = None,
) -> None:
    """Queue a change row in the caller's transaction: it commits or rolls back with the write."""
    session.add(
        SyncChange(
            id=uuid7(), user_id=user_id, resource=resource, resource_id=resource_id,
            local_date=local_date,
        )
    )  # fmt: skip


async def changes_since(
    session: AsyncSession, user_id: UUID, cursor: UUID | None, limit: int
) -> tuple[list[SyncChange], bool]:
    # shortcut: ids are made before commit, so two writes for one user committing out of order
    # could hide the earlier one from a cursor already past it; the phone also refetches its
    # live workout on every pull. Move to a commit-ordered sequence if multi-device use grows.
    query = select(SyncChange).where(SyncChange.user_id == user_id)
    if cursor is not None:
        query = query.where(SyncChange.id > cursor)
    rows = list((await session.scalars(query.order_by(SyncChange.id).limit(limit + 1))).all())
    return rows[:limit], len(rows) > limit
