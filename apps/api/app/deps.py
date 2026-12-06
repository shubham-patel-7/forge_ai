"""Shared dependencies: authentication, request context and the owned-resource lookup (rule 4)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db.models import RefreshToken, User
from app.db.session import get_session
from app.errors import ApiError, not_found
from app.security import InvalidTokenError, decode_access_token

_bearer = HTTPBearer(auto_error=False, description="Short-lived JWT access token")

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@dataclass(frozen=True)
class AuthContext:
    user_id: UUID
    family_id: UUID


@dataclass(frozen=True)
class RequestInfo:
    """Technical request context for rate limiting and the audit log. No health data."""

    request_id: str | None
    client_ip: str


def request_info(request: Request) -> RequestInfo:
    return RequestInfo(
        request_id=getattr(request.state, "request_id", None),
        client_ip=request.client.host if request.client else "unknown",
    )


RequestInfoDep = Annotated[RequestInfo, Depends(request_info)]


async def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: SessionDep,
    settings: SettingsDep,
) -> AuthContext:
    """Resolve the caller from the access token.

    The account and the token family are checked on every request, so signing out or
    deleting the account cuts access at once instead of when the token expires.
    """
    if credentials is None:
        raise ApiError(401, "unauthenticated", "An access token is required.")
    try:
        claims = decode_access_token(credentials.credentials, settings)
    except InvalidTokenError:
        raise ApiError(401, "invalid_token", "The access token is invalid or expired.") from None

    family_is_live = exists().where(
        RefreshToken.family_id == claims.family_id,
        RefreshToken.user_id == claims.user_id,
        RefreshToken.revoked_at.is_(None),
        RefreshToken.expires_at > datetime.now(UTC),
    )
    row = (
        await session.execute(
            select(User.status, User.deleted_at, family_is_live).where(User.id == claims.user_id)
        )
    ).one_or_none()
    if row is None or row[0] != "active" or row[1] is not None or not row[2]:
        raise ApiError(401, "invalid_token", "This session has ended. Please sign in again.")
    return AuthContext(user_id=claims.user_id, family_id=claims.family_id)


CurrentUser = Annotated[AuthContext, Depends(current_user)]

IdempotencyKey = Annotated[
    UUID | None,
    Header(
        alias="Idempotency-Key",
        description="Client-generated UUID. A repeated key returns the first response.",
    ),
]


class _Getter(Protocol):
    async def get(self, entity: type[Any], ident: UUID) -> Any | None: ...


async def get_owned_or_404[T](
    session: _Getter, model: type[T], resource_id: UUID, user_id: UUID
) -> T:
    """Return the row only if it exists, is not soft-deleted and belongs to `user_id`.

    A row owned by someone else is indistinguishable from a missing one.
    """
    row = await session.get(model, resource_id)
    if row is None:
        not_found()
    if getattr(row, "user_id", None) != user_id:
        not_found()
    if getattr(row, "deleted_at", None) is not None:
        not_found()
    return row  # type: ignore[no-any-return]
