"""Audit log for sensitive account actions. Append-only; never contains health data."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog
from app.deps import RequestInfo

# Keys that may appear in audit metadata. Anything else is a bug: health data must not leak
# into the audit trail (build plan §4, "No health data in logs").
ALLOWED_META_KEYS = frozenset({"device_label", "reason", "purpose", "granted", "kind", "fields"})


def record(
    session: AsyncSession,
    *,
    action: str,
    user_id: UUID | None,
    info: RequestInfo,
    resource_type: str | None = None,
    resource_id: UUID | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    """Queue an audit row in the caller's transaction."""
    meta = meta or {}
    unexpected = set(meta) - ALLOWED_META_KEYS
    if unexpected:
        raise ValueError(f"audit metadata keys not allowed: {sorted(unexpected)}")
    session.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=info.request_id,
            meta=meta,
        )
    )
