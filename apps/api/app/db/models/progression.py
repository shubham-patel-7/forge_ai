"""Progression history, personal records and daily recovery logs (docs/erd.md §5, ADR 0014)."""

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedMixin, IdMixin, TimestampMixin, in_set

ACTIONS = (
    "increase",
    "hold",
    "reduce",
    "add_reps",
    "change_sets",
    "deload_flag",
    "blocked_pain",
    "insufficient_data",
)
METHODS = ("double_progression", "linear", "rir_based", "modality_specific")
CONFIDENCE = ("low", "medium", "high")
RECORD_TYPES = ("e1rm", "load", "reps_at_load", "time_at_distance", "jump_height")


def _fk(target: str) -> Mapped[UUID]:
    return mapped_column(
        PG_UUID(as_uuid=True), ForeignKey(target, ondelete="CASCADE"), nullable=False
    )


class ProgressionHistory(Base, IdMixin, CreatedMixin):
    """One recommendation, made when a workout is completed. Immutable (rule 6)."""

    __tablename__ = "progression_history"

    user_id: Mapped[UUID] = _fk("users.id")
    exercise_id: Mapped[UUID] = _fk("exercises.id")
    exercise_session_id: Mapped[UUID] = _fk("exercise_sessions.id")
    action: Mapped[str] = mapped_column(Text, nullable=False)
    new_load_kg: Mapped[float | None] = mapped_column(Numeric(7, 2))
    new_reps: Mapped[int | None] = mapped_column(Integer)
    new_sets: Mapped[int | None] = mapped_column(Integer)
    new_duration_s: Mapped[int | None] = mapped_column(Integer)
    reason_code: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    confidence: Mapped[str] = mapped_column(Text, nullable=False)
    method: Mapped[str] = mapped_column(Text, nullable=False)
    engine_version: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        CheckConstraint(in_set("action", ACTIONS), name="action"),
        CheckConstraint(in_set("method", METHODS), name="method"),
        CheckConstraint(in_set("confidence", CONFIDENCE), name="confidence"),
        UniqueConstraint("exercise_session_id", name="uq_progression_history_exercise_session"),
        Index("ix_progression_history_user_exercise", "user_id", "exercise_id", "created_at"),
    )


class PersonalRecord(Base, IdMixin, CreatedMixin):
    """A set that beat the previous best. Low-confidence e1RMs are never stored."""

    __tablename__ = "personal_records"

    user_id: Mapped[UUID] = _fk("users.id")
    exercise_id: Mapped[UUID] = _fk("exercises.id")
    exercise_session_id: Mapped[UUID] = _fk("exercise_sessions.id")
    set_log_id: Mapped[UUID] = _fk("set_logs.id")
    record_type: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[float] = mapped_column(Numeric(8, 2), nullable=False)
    distance_m: Mapped[float | None] = mapped_column(Numeric(8, 2))
    formula_name: Mapped[str | None] = mapped_column(Text)
    formula_version: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(Text, nullable=False)
    achieved_on: Mapped[date] = mapped_column(Date, nullable=False)

    __table_args__ = (
        CheckConstraint(in_set("record_type", RECORD_TYPES), name="type"),
        CheckConstraint(in_set("confidence", CONFIDENCE), name="confidence"),
        UniqueConstraint("set_log_id", "record_type", name="uq_personal_records_set_type"),
        Index("ix_personal_records_user_exercise", "user_id", "exercise_id", "record_type"),
    )


class RecoveryLog(Base, IdMixin, TimestampMixin):
    """The daily readiness check (science spec §4). Soreness is stored but never scored."""

    __tablename__ = "recovery_logs"

    user_id: Mapped[UUID] = _fk("users.id")
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    sleep_hours: Mapped[float | None] = mapped_column(Numeric(4, 2))
    sleep_quality: Mapped[int | None] = mapped_column(Integer)
    soreness: Mapped[int | None] = mapped_column(Integer)
    fatigue: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        CheckConstraint("sleep_hours BETWEEN 0 AND 24", name="sleep_hours"),
        CheckConstraint(
            "sleep_quality BETWEEN 1 AND 5 AND soreness BETWEEN 1 AND 5 "
            "AND fatigue BETWEEN 1 AND 5",
            name="scores",
        ),
        CheckConstraint(in_set("source", ("user_entered", "measured")), name="source"),
        UniqueConstraint("user_id", "local_date", name="uq_recovery_logs_user_date"),
    )
