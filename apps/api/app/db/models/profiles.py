"""Profile, preferences, screening, limitations, measurements, assessment (docs/erd.md §2)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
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

from app.db.base import Base, CreatedMixin, IdMixin, OwnedMixin, TimestampMixin, in_set

SEXES = ("male", "female", "average")
EXPERIENCE_LEVELS = ("beginner", "intermediate", "advanced")
ACTIVITY_LEVELS = ("sedentary", "light", "moderate", "high", "very_high")
GOALS = (
    "fat_loss",
    "maintenance",
    "muscle_gain",
    "recomposition",
    "athletic_performance",
    "mobility",
)
DIET_TYPES = ("vegetarian", "eggetarian", "non_vegetarian", "vegan")
SCREENING_KINDS = ("parq", "scoff", "special_situation")
SCREENING_OUTCOMES = (
    "clear",
    "parq_positive",
    "ed_positive",
    "pregnancy_postpartum",
    "diabetes_medicated",
    "kidney_disease",
    "cardiac_or_hypertension",
    "recent_surgery_injury",
)
LIMITATION_TAGS = (
    "shoulder",
    "knee",
    "low_back",
    "wrist",
    "elbow",
    "ankle",
    "achilles",
    "hamstring",
    "high_impact",
)
MEASUREMENT_METRICS = ("waist_cm", "neck_cm", "hip_cm", "body_fat_pct")
MEASUREMENT_SOURCES = ("measured", "user_entered", "estimated")
SOURCES = ("measured", "calculated", "estimated", "user_entered")
ASSESSMENT_METRICS = (
    "bmi",
    "whtr",
    "body_fat_pct",
    "fat_mass_kg",
    "lean_mass_kg",
    "bmr_kcal",
    "tdee_kcal",
)


class UserProfile(Base, IdMixin, TimestampMixin, OwnedMixin):
    """Created at registration with date of birth and timezone; onboarding fills the rest."""

    __tablename__ = "user_profiles"

    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    sex_for_equations: Mapped[str | None] = mapped_column(Text)
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    experience_level: Mapped[str | None] = mapped_column(Text)
    training_age_months: Mapped[int | None] = mapped_column(Integer)
    activity_level: Mapped[str | None] = mapped_column(Text)
    primary_goal: Mapped[str | None] = mapped_column(Text)
    diet_type: Mapped[str | None] = mapped_column(Text)
    training_days_per_week: Mapped[int | None] = mapped_column(Integer)
    session_duration_min: Mapped[int | None] = mapped_column(Integer)
    region: Mapped[str | None] = mapped_column(Text)
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("user_id"),
        # Backstop for the 18+ rule (science spec §2.1). One day of slack covers time zones;
        # the service applies the exact rule on the user's local date.
        CheckConstraint(
            "date_of_birth <= ((created_at AT TIME ZONE 'UTC')::date + 1 - interval '18 years')",
            name="adult",
        ),
        CheckConstraint("height_cm BETWEEN 100 AND 250", name="height_range"),
        CheckConstraint("training_age_months >= 0", name="training_age"),
        CheckConstraint("training_days_per_week BETWEEN 2 AND 6", name="training_days"),
        CheckConstraint("session_duration_min BETWEEN 15 AND 180", name="session_duration"),
        CheckConstraint(in_set("sex_for_equations", SEXES), name="sex"),
        CheckConstraint(in_set("experience_level", EXPERIENCE_LEVELS), name="experience"),
        CheckConstraint(in_set("activity_level", ACTIVITY_LEVELS), name="activity"),
        CheckConstraint(in_set("primary_goal", GOALS), name="goal"),
        CheckConstraint(in_set("diet_type", DIET_TYPES), name="diet"),
    )


class UserPreferences(Base, IdMixin, TimestampMixin, OwnedMixin):
    __tablename__ = "user_preferences"

    unit_system: Mapped[str] = mapped_column(Text, nullable=False, server_default="metric")
    bmi_cutoff_set: Mapped[str] = mapped_column(Text, nullable=False, server_default="who")
    bmr_equation: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="mifflin_st_jeor"
    )
    day_type_targets_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    maintenance_auto_adjust: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    exercise_calories_added: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    cycle_aware_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    __table_args__ = (
        UniqueConstraint("user_id"),
        CheckConstraint(in_set("unit_system", ("metric", "imperial")), name="unit_system"),
        CheckConstraint(in_set("bmi_cutoff_set", ("who", "asian", "india")), name="bmi_cutoffs"),
        CheckConstraint(
            in_set("bmr_equation", ("mifflin_st_jeor", "katch_mcardle")), name="bmr_equation"
        ),
        # Policy, not a preference: logged workouts never add calories (ADR 0005).
        CheckConstraint("exercise_calories_added = false", name="no_double_counting"),
    )


class SafetyScreening(Base, IdMixin, CreatedMixin, OwnedMixin):
    """Append-only. Stores the outcome flag only, never the answers (science spec §2.1).

    One submission can produce several rows (special situations); they share
    `submission_id`. The newest submission per kind is the current state.
    """

    __tablename__ = "safety_screenings"

    submission_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    outcome_flag: Mapped[str] = mapped_column(Text, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    clearance_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    questionnaire_version: Mapped[str] = mapped_column(Text, nullable=False)
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(in_set("kind", SCREENING_KINDS), name="kind"),
        CheckConstraint(in_set("outcome_flag", SCREENING_OUTCOMES), name="outcome"),
        Index(
            "ix_safety_screenings_user_kind_completed", "user_id", "kind", text("completed_at DESC")
        ),
    )


class UserLimitation(Base, IdMixin, TimestampMixin, OwnedMixin):
    __tablename__ = "user_limitations"

    limitation_tag: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    __table_args__ = (
        UniqueConstraint("user_id", "limitation_tag"),
        CheckConstraint(in_set("limitation_tag", LIMITATION_TAGS), name="tag"),
    )


class BodyMeasurement(Base, IdMixin, TimestampMixin, OwnedMixin):
    __tablename__ = "body_measurements"

    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    metric: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "local_date", "metric"),
        CheckConstraint(in_set("metric", MEASUREMENT_METRICS), name="metric"),
        CheckConstraint(in_set("source", MEASUREMENT_SOURCES), name="source"),
        CheckConstraint("value > 0", name="positive"),
    )


class AssessmentSnapshot(Base, IdMixin, CreatedMixin, OwnedMixin):
    """Append-only record of each calculated value the user was shown, with its inputs."""

    __tablename__ = "assessment_snapshots"

    metric: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    formula_name: Mapped[str | None] = mapped_column(Text)
    formula_version: Mapped[str | None] = mapped_column(Text)
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        CheckConstraint(in_set("metric", ASSESSMENT_METRICS), name="metric"),
        CheckConstraint(in_set("source", SOURCES), name="source"),
        Index(
            "ix_assessment_snapshots_user_metric_created",
            "user_id",
            "metric",
            text("created_at DESC"),
        ),
    )
