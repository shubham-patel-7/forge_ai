"""Nutrition tables: weigh-ins (M1), goals, targets, habits and maintenance (M6)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedMixin, IdMixin, OwnedMixin, TimestampMixin, in_set


class WeightLog(Base, IdMixin, TimestampMixin, OwnedMixin):
    """One weigh-in per local day. The only place body weight is stored (docs/erd.md §6)."""

    __tablename__ = "weight_logs"

    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    # Filled by the trend engine in M6. Null means "no trend yet", never a copy of the raw value.
    trend_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    trend_formula_version: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default="user_entered")
    day_flag: Mapped[str] = mapped_column(Text, nullable=False, server_default="none")

    __table_args__ = (
        UniqueConstraint("user_id", "local_date"),
        CheckConstraint("weight_kg > 25 AND weight_kg < 400", name="weight_range"),
        CheckConstraint(in_set("source", ("measured", "user_entered")), name="source"),
        CheckConstraint(in_set("day_flag", ("none", "travel", "illness")), name="day_flag"),
    )


# --- M6: goals, targets, habits, days, maintenance (docs/erd.md §6, ADR 0015) ---------------

GOAL_TYPES = (
    "fat_loss", "maintenance", "muscle_gain", "recomposition", "athletic_performance", "mobility"
)  # fmt: skip
DAY_TYPES = ("heavy", "moderate", "easy", "play", "rest")
HABITS = ("steps", "sleep_hours")
MAINTENANCE_STATUSES = (
    "insufficient_data", "no_change", "proposed", "approved", "ignored", "auto_applied"
)  # fmt: skip


def _fk(target: str, *, nullable: bool = False) -> Mapped[UUID]:
    return mapped_column(
        PG_UUID(as_uuid=True), ForeignKey(target, ondelete="CASCADE"), nullable=nullable
    )


class NutritionGoal(Base, IdMixin, TimestampMixin, OwnedMixin):
    __tablename__ = "nutrition_goals"

    goal_type: Mapped[str] = mapped_column(Text, nullable=False)
    deficit_input_kind: Mapped[str | None] = mapped_column(Text)
    deficit_input_value: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    surplus_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    effective_rate_pct_per_week: Mapped[Decimal | None] = mapped_column(Numeric(5, 3))
    clamped_by_rail: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    clamp_reason: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    goal_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    day_type_targets: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ended_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")

    __table_args__ = (
        CheckConstraint(in_set("goal_type", GOAL_TYPES), name="goal_type"),
        CheckConstraint(in_set("status", ("active", "ended")), name="status"),
        CheckConstraint(
            in_set("deficit_input_kind", ("rate_pct", "kcal_per_day")), name="deficit_kind"
        ),
        Index(
            "uq_nutrition_goals_active",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )


class CalorieTarget(Base, IdMixin, CreatedMixin, OwnedMixin):
    """Immutable: a change of target is a new row (rule 6)."""

    __tablename__ = "calorie_target_history"

    nutrition_goal_id: Mapped[UUID] = _fk("nutrition_goals.id")
    calories_kcal: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    protein_g: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    fat_g: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    carbs_g: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    fibre_g: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    maintenance_kcal: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    maintenance_source: Mapped[str] = mapped_column(Text, nullable=False)
    protein_basis: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default="calculated")
    formula_name: Mapped[str] = mapped_column(Text, nullable=False)
    formula_version: Mapped[str] = mapped_column(Text, nullable=False)
    change_reason: Mapped[str] = mapped_column(Text, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "abs(protein_g * 4 + carbs_g * 4 + fat_g * 9 - calories_kcal)"
            " <= greatest(5, 0.02 * calories_kcal)",
            name="macros_reconcile",
        ),
        CheckConstraint(in_set("source", ("calculated", "user_entered")), name="source"),
        CheckConstraint(
            in_set("protein_basis", ("body_weight", "lean_mass", "goal_weight")), name="basis"
        ),
        CheckConstraint(
            in_set("maintenance_source", ("formula", "observed")), name="maintenance_source"
        ),
        Index("ix_calorie_target_history_user_from", "user_id", text("effective_from DESC")),
    )


class DayTypeTarget(Base, IdMixin):
    __tablename__ = "day_type_macro_targets"

    calorie_target_id: Mapped[UUID] = _fk("calorie_target_history.id")
    day_type: Mapped[str] = mapped_column(Text, nullable=False)
    calories_kcal: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    protein_g: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    fat_g: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    carbs_g: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)

    __table_args__ = (
        UniqueConstraint("calorie_target_id", "day_type"),
        CheckConstraint(in_set("day_type", DAY_TYPES), name="day_type"),
    )


class HabitTarget(Base, IdMixin, OwnedMixin):
    __tablename__ = "habit_targets"

    nutrition_goal_id: Mapped[UUID] = _fk("nutrition_goals.id")
    habit: Mapped[str] = mapped_column(Text, nullable=False)
    target_min: Mapped[Decimal] = mapped_column(Numeric(8, 1), nullable=False)
    target_max: Mapped[Decimal] = mapped_column(Numeric(8, 1), nullable=False)

    __table_args__ = (
        UniqueConstraint("nutrition_goal_id", "habit"),
        CheckConstraint(in_set("habit", HABITS), name="habit"),
    )


class HabitLog(Base, IdMixin, TimestampMixin, OwnedMixin):
    __tablename__ = "habit_logs"

    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    habit: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(8, 1), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default="user_entered")

    __table_args__ = (
        UniqueConstraint("user_id", "local_date", "habit"),
        CheckConstraint(in_set("habit", HABITS), name="habit"),
        CheckConstraint("value >= 0", name="value"),
        CheckConstraint(in_set("source", ("measured", "user_entered")), name="source"),
    )


class NutritionDay(Base, IdMixin, TimestampMixin, OwnedMixin):
    """Whether a day was completely logged (science spec §7.1). Only those days count."""

    __tablename__ = "nutrition_days"

    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    complete_logged_day: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    cycle_phase: Mapped[str | None] = mapped_column(Text)
    excluded_from_maintenance: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )

    __table_args__ = (UniqueConstraint("user_id", "local_date"),)


class MaintenanceEstimate(Base, IdMixin, CreatedMixin, OwnedMixin):
    """Immutable apart from status and decided_at. Always an estimate."""

    __tablename__ = "maintenance_estimates"

    status: Mapped[str] = mapped_column(Text, nullable=False)
    insufficient_reason: Mapped[str | None] = mapped_column(Text)
    observed_tdee_kcal: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    formula_tdee_kcal: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    blended_tdee_kcal: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    blend_weight: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    base_maintenance_kcal: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    proposed_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    window_start: Mapped[date] = mapped_column(Date, nullable=False)
    window_end: Mapped[date] = mapped_column(Date, nullable=False)
    data_quality: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    engine_version: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(in_set("status", MAINTENANCE_STATUSES), name="status"),
        Index("ix_maintenance_estimates_user_created", "user_id", text("created_at DESC")),
    )
