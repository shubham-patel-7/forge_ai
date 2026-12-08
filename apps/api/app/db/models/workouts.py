"""Live workouts (docs/erd.md §5). Ids are made on the phone (ADR 0002)."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedMixin, TimestampMixin, in_set
from app.db.models.exercises import MODALITIES


def _owner() -> Mapped[UUID]:
    return mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )


def _client_id() -> Mapped[UUID]:
    return mapped_column(PG_UUID(as_uuid=True), primary_key=True)


class WorkoutSession(Base, TimestampMixin):
    __tablename__ = "workout_sessions"

    id: Mapped[UUID] = _client_id()
    user_id: Mapped[UUID] = _owner()
    program_day_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("program_days.id", ondelete="SET NULL")
    )
    program_version_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("program_versions.id", ondelete="SET NULL")
    )
    title: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    intensity_tag: Mapped[str | None] = mapped_column(Text)
    # What the plan asked of this week when the session began (phase, volume multiplier).
    week_modifiers_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active_duration_s: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            in_set("status", ("active", "paused", "completed", "abandoned")), name="status"
        ),
        CheckConstraint("active_duration_s >= 0", name="duration"),
        # One live session per person: a second device is told about the first.
        Index(
            "uq_workout_sessions_one_live",
            "user_id",
            unique=True,
            postgresql_where=text("status IN ('active', 'paused')"),
        ),
        Index("ix_workout_sessions_user_date", "user_id", text("local_date DESC")),
    )


class ExerciseSession(Base):
    __tablename__ = "exercise_sessions"

    id: Mapped[UUID] = _client_id()
    workout_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("workout_sessions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = _owner()
    # Never overwritten: a swap sets `performed_exercise_id` (rule 6).
    planned_exercise_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("exercises.id"), nullable=False
    )
    performed_exercise_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("exercises.id"), nullable=False
    )
    template_slot_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("template_slots.id", ondelete="SET NULL")
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    logging_modality: Mapped[str] = mapped_column(Text, nullable=False)
    prescription_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    quality_over_fatigue: Mapped[bool] = mapped_column(Boolean, nullable=False)
    rir_floor: Mapped[float] = mapped_column(Numeric(3, 1), nullable=False, server_default="0")
    substitution_reason: Mapped[str | None] = mapped_column(Text)
    pain_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    skipped: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # There is no `done` column: it is derived from the sets (rule 7).

    __table_args__ = (
        # Deferred so a reorder can swap two positions inside one statement batch.
        UniqueConstraint("workout_session_id", "position", deferrable=True, initially="DEFERRED"),
        CheckConstraint(in_set("logging_modality", MODALITIES), name="modality"),
    )


class SetLog(Base):
    __tablename__ = "set_logs"

    id: Mapped[UUID] = _client_id()
    exercise_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("exercise_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[UUID] = _owner()
    set_index: Mapped[int] = mapped_column(Integer, nullable=False)
    set_type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    reps: Mapped[int | None] = mapped_column(Integer)
    load_kg: Mapped[float | None] = mapped_column(Numeric(7, 2))
    duration_s: Mapped[int | None] = mapped_column(Integer)
    distance_m: Mapped[float | None] = mapped_column(Numeric(8, 2))
    rir: Mapped[float | None] = mapped_column(Numeric(3, 1))
    rpe: Mapped[float | None] = mapped_column(Numeric(3, 1))
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    pain_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text)
    client_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    server_received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False
    )
    # A deleted set stays as a tombstone so a late, older edit cannot bring it back.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(in_set("set_type", ("warmup", "working", "drop", "failure")), name="type"),
        CheckConstraint(in_set("status", ("pending", "completed", "skipped")), name="status"),
        CheckConstraint("reps >= 0", name="reps"),
        CheckConstraint("load_kg >= 0", name="load"),
        CheckConstraint("rir BETWEEN 0 AND 10", name="rir"),
        Index(
            "uq_set_logs_index_live",
            "exercise_session_id",
            "set_index",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_set_logs_user", "user_id"),
    )


class ClientOperation(Base, CreatedMixin):
    """One row per operation the phone has sent, so a repeat changes nothing (rule 5)."""

    __tablename__ = "client_operations"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = _owner()
    client_op_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    op_type: Mapped[str] = mapped_column(Text, nullable=False)
    result: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (UniqueConstraint("user_id", "client_op_id"),)


SYNC_RESOURCES = ("workout_session", "food_log", "weight_log", "recovery_log")


class SyncChange(Base, CreatedMixin):
    """One row per change another device may need to pull (ADR 0017). The uuid7 id is the cursor."""

    __tablename__ = "sync_changes"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = _owner()
    resource: Mapped[str] = mapped_column(Text, nullable=False)
    resource_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    local_date: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint(in_set("resource", SYNC_RESOURCES), name="resource"),
        Index("ix_sync_changes_user_id", "user_id", "id"),
    )
