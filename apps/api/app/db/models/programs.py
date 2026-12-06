"""Programmes: blocks of weeks made of slot templates (docs/erd.md §4).

Versions and everything under them are never updated: an edit writes a new version (rule 6).
"""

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
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedMixin, IdMixin, TimestampMixin, in_set


def _child(target: str) -> Mapped[UUID]:
    return mapped_column(
        PG_UUID(as_uuid=True), ForeignKey(target, ondelete="CASCADE"), nullable=False
    )


class TrainingProgram(Base, IdMixin, TimestampMixin):
    """A user's programme. The curated library lives in `app/seed`, not in this table."""

    __tablename__ = "training_programs"

    user_id: Mapped[UUID] = _child("users.id")
    library_key: Mapped[str | None] = mapped_column(Text)  # set when started from the library
    name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    activated_on: Mapped[date | None] = mapped_column(Date)  # local date; week 1 starts here
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(in_set("status", ("draft", "active", "archived")), name="status"),
        Index(
            "uq_training_programs_one_active",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active' AND deleted_at IS NULL"),
        ),
    )


class ProgramVersion(Base, IdMixin, CreatedMixin):
    __tablename__ = "program_versions"

    program_id: Mapped[UUID] = _child("training_programs.id")
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    planner_version: Mapped[str | None] = mapped_column(Text)
    generation_inputs: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    __table_args__ = (
        UniqueConstraint("program_id", "version_number"),
        CheckConstraint(
            in_set("created_by", ("user", "planner", "coach_proposal")), name="created_by"
        ),
    )


class ProgramWeek(Base, IdMixin):
    __tablename__ = "program_weeks"

    program_version_id: Mapped[UUID] = _child("program_versions.id")
    week_number: Mapped[int] = mapped_column(Integer, nullable=False)
    phase_name: Mapped[str] = mapped_column(Text, nullable=False)
    volume_multiplier: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    intensity_band: Mapped[str | None] = mapped_column(Text)
    focus: Mapped[str | None] = mapped_column(Text)
    is_planned_deload: Mapped[bool] = mapped_column(Boolean, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("program_version_id", "week_number"),
        CheckConstraint("volume_multiplier BETWEEN 0.3 AND 1.5", name="multiplier"),
    )


class ProgramDay(Base, IdMixin):
    __tablename__ = "program_days"

    program_week_id: Mapped[UUID] = _child("program_weeks.id")
    day_index: Mapped[int] = mapped_column(Integer, nullable=False)
    intensity_tag: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    optional: Mapped[bool] = mapped_column(Boolean, nullable=False)
    estimated_duration_min: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint("program_week_id", "day_index"),
        CheckConstraint("day_index BETWEEN 0 AND 6", name="day_index"),
        CheckConstraint(
            in_set("intensity_tag", ("heavy", "moderate", "easy", "play", "rest")),
            name="intensity",
        ),
    )


class TemplateSlot(Base, IdMixin):
    __tablename__ = "template_slots"

    program_day_id: Mapped[UUID] = _child("program_days.id")
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    intent: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    allowed_pattern_slugs: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    logging_modality: Mapped[str] = mapped_column(Text, nullable=False)
    prescription: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    quality_over_fatigue: Mapped[bool] = mapped_column(Boolean, nullable=False)

    __table_args__ = (
        UniqueConstraint("program_day_id", "position"),
        # Rule 14: quality work carries no RIR target.
        CheckConstraint(
            "NOT quality_over_fatigue OR NOT (prescription ? 'rir_target')",
            name="no_rir_on_quality",
        ),
    )


class ProgramDayExercise(Base, IdMixin):
    __tablename__ = "program_day_exercises"

    template_slot_id: Mapped[UUID] = _child("template_slots.id")
    exercise_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("exercises.id", ondelete="CASCADE"), nullable=False
    )
    resolution_reason: Mapped[str | None] = mapped_column(Text)
    is_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False)

    __table_args__ = (UniqueConstraint("template_slot_id"),)
