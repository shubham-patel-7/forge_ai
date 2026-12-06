"""Queries for accounts, tokens, consents and account jobs."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AccountJob, Consent, RefreshToken, User, UserPreferences


async def live_user_by_email(session: AsyncSession, email: str) -> User | None:
    result = await session.execute(
        select(User).where(User.email == email, User.deleted_at.is_(None))
    )
    return result.scalar_one_or_none()


async def live_user(session: AsyncSession, user_id: UUID) -> User | None:
    result = await session.execute(
        select(User).where(User.id == user_id, User.deleted_at.is_(None))
    )
    return result.scalar_one_or_none()


async def refresh_token_for_update(session: AsyncSession, token_hash: str) -> RefreshToken | None:
    result = await session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    )
    return result.scalar_one_or_none()


async def revoke_family(session: AsyncSession, family_id: UUID, now: datetime) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def revoke_all(
    session: AsyncSession, user_id: UUID, now: datetime, *, keep_family: UUID | None = None
) -> None:
    stmt = (
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    if keep_family is not None:
        stmt = stmt.where(RefreshToken.family_id != keep_family)
    await session.execute(stmt)


async def preferences(session: AsyncSession, user_id: UUID) -> UserPreferences:
    result = await session.execute(
        select(UserPreferences).where(UserPreferences.user_id == user_id)
    )
    return result.scalar_one()


async def current_consents(session: AsyncSession, user_id: UUID) -> list[Consent]:
    """The newest row per purpose."""
    result = await session.execute(
        select(Consent)
        .where(Consent.user_id == user_id)
        .ext(distinct_on(Consent.purpose))
        .order_by(Consent.purpose, Consent.recorded_at.desc(), Consent.id.desc())
    )
    return list(result.scalars())


async def open_job(session: AsyncSession, user_id: UUID, kind: str) -> AccountJob | None:
    result = await session.execute(
        select(AccountJob).where(
            AccountJob.user_id == user_id,
            AccountJob.kind == kind,
            AccountJob.status.in_(("queued", "running")),
        )
    )
    return result.scalar_one_or_none()
