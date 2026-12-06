"""Engines and session factories.

The API uses the async engine. Background jobs (Celery) are synchronous and use their own
engine on the same URL.
"""

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

# Instants always come back in UTC, whatever the server's own time zone is.
_UTC = {"options": "-c timezone=UTC"}


@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(get_settings().database_url, pool_pre_ping=True, connect_args=_UTC)


@lru_cache
def _session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with _session_factory()() as session:
        yield session


@lru_cache
def get_sync_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True, connect_args=_UTC)


def sync_session() -> Session:
    return sessionmaker(get_sync_engine(), expire_on_commit=False)()
