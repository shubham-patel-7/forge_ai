"""Accounts, tokens, consent, audit and account jobs (docs/erd.md §2)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedMixin, IdMixin, OwnedMixin, TimestampMixin, in_set

USER_STATUSES = ("active", "locked", "pending_deletion")
CONSENT_PURPOSES = ("terms", "health_data", "ai_coach", "analytics", "marketing")
JOB_KINDS = ("export", "delete")
JOB_STATUSES = ("queued", "running", "done", "failed")


class User(Base, IdMixin, TimestampMixin):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(CITEXT, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    # Set when deletion is requested. The row is purged after the grace period (ADR 0009).
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(in_set("status", USER_STATUSES), name="status"),
        Index(
            "uq_users_email_live", "email", unique=True, postgresql_where=text("deleted_at IS NULL")
        ),
    )


class RefreshToken(Base, IdMixin, CreatedMixin, OwnedMixin):
    __tablename__ = "refresh_tokens"

    family_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    replaced_by_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("refresh_tokens.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    device_label: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_refresh_tokens_user_family", "user_id", "family_id"),)


class Consent(Base, IdMixin, OwnedMixin):
    """Append-only. The newest row per (user, purpose) is the current state."""

    __tablename__ = "consents"

    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    document_version: Mapped[str] = mapped_column(Text, nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(in_set("purpose", CONSENT_PURPOSES), name="purpose"),
        Index("ix_consents_user_purpose_recorded", "user_id", "purpose", text("recorded_at DESC")),
    )


class AuditLog(Base, IdMixin, CreatedMixin):
    """Append-only. Survives account deletion with the user reference removed."""

    __tablename__ = "audit_logs"

    user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    resource_type: Mapped[str | None] = mapped_column(Text)
    resource_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    request_id: Mapped[str | None] = mapped_column(Text)
    # Never health data: only technical context such as a device label or a reason code.
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    __table_args__ = (Index("ix_audit_logs_user_created", "user_id", text("created_at DESC")),)


class AccountJob(Base, IdMixin, TimestampMixin, OwnedMixin):
    __tablename__ = "account_jobs"

    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    result_object_key: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(in_set("kind", JOB_KINDS), name="kind"),
        CheckConstraint(in_set("status", JOB_STATUSES), name="status"),
        Index("ix_account_jobs_user_kind_created", "user_id", "kind", text("created_at DESC")),
        Index(
            "uq_account_jobs_one_open_per_kind",
            "user_id",
            "kind",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )
