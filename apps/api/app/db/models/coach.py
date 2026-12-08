"""Coach conversations, proposals and the recommendation audit (docs/erd.md §8, ADR 0016)."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedMixin, IdMixin, OwnedMixin, TimestampMixin, in_set

ROLES = ("user", "assistant")
MODES = ("rules", "llm")
ACTION_TYPES = ("calorie_target", "exercise_swap", "maintenance_adjust")
ACTION_STATUSES = ("pending", "confirmed", "declined", "expired", "failed")
AUDIT_KINDS = (
    "chat",
    "refusal",
    "validator_fallback",
    "llm_unavailable",
    "proposal",
    "confirm",
    "decline",
)


class CoachConversation(Base, IdMixin, TimestampMixin, OwnedMixin):
    """Deleting a conversation removes it and its messages for good (ADR 0016)."""

    __tablename__ = "coach_conversations"

    title: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_coach_conversations_user_updated", "user_id", "updated_at"),)


class CoachMessage(Base, IdMixin, CreatedMixin, OwnedMixin):
    __tablename__ = "coach_messages"

    conversation_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("coach_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    cards: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    mode: Mapped[str | None] = mapped_column(Text)  # who wrote an assistant reply
    model: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))

    __table_args__ = (
        CheckConstraint(in_set("role", ROLES), name="role"),
        CheckConstraint(f"mode IS NULL OR {in_set('mode', MODES)}", name="mode"),
        Index("ix_coach_messages_conversation_created", "conversation_id", "created_at"),
        Index("ix_coach_messages_user_created", "user_id", "created_at"),
    )


class PendingAction(Base, IdMixin, CreatedMixin, OwnedMixin):
    """The only way the coach changes anything: a proposal the user confirms. The payload
    goes through the owning service again at confirmation, so every rail is re-checked."""

    __tablename__ = "pending_actions"

    coach_message_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("coach_messages.id", ondelete="SET NULL")
    )
    action_type: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(in_set("action_type", ACTION_TYPES), name="action_type"),
        CheckConstraint(in_set("status", ACTION_STATUSES), name="status"),
        Index("ix_pending_actions_user_status", "user_id", "status", "created_at"),
    )


class RecommendationAuditLog(Base, IdMixin, CreatedMixin):
    """Append-only. Hashes and codes only, never message text; survives account deletion
    with the user reference removed (like audit_logs)."""

    __tablename__ = "recommendation_audit_logs"

    user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    origin: Mapped[str] = mapped_column(Text, nullable=False, server_default="coach")
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    model_or_engine_version: Mapped[str] = mapped_column(Text, nullable=False)
    inputs_ref: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    output: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    validator_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    __table_args__ = (
        CheckConstraint(in_set("kind", AUDIT_KINDS), name="kind"),
        Index("ix_recommendation_audit_logs_user_created", "user_id", "created_at"),
    )
