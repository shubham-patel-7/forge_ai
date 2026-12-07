"""Reference data, exercises and the user's equipment (docs/erd.md §3).

`exercise_media` is not created: there is no licensed media yet.
"""

from datetime import date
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
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, synonym

from app.db.base import Base, IdMixin, TimestampMixin, in_set

MODALITIES = (
    "load_reps",
    "bodyweight_reps",
    "assisted_reps",
    "timed",
    "distance_time",
    "jump",
    "throw",
    "cardio_zone",
    "mobility",
    "free_activity",
)
# ADR 0013. "not accessible today" is a separate per-day override (`user_equipment_state`).
EQUIPMENT_STATES = ("available", "limited", "busy", "occasional", "unavailable")
PLAN_STATES = frozenset({"available", "limited", "busy"})  # a programme may rely on these
NOW_STATES = PLAN_STATES | {"occasional"}  # usable during a workout you are doing now
FIDELITIES = ("close", "partial", "loose")


def _fk(target: str, **kw: Any) -> Mapped[UUID]:
    return mapped_column(PG_UUID(as_uuid=True), ForeignKey(target, ondelete="CASCADE"), **kw)


class DataSource(Base, IdMixin, TimestampMixin):
    __tablename__ = "data_sources"

    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    licence: Mapped[str] = mapped_column(Text, nullable=False)
    licence_url: Mapped[str | None] = mapped_column(Text)
    attribution_text: Mapped[str] = mapped_column(Text, nullable=False)
    # ODbL and similar: data from this source must stay separable and keep its licence.
    share_alike: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    reviewed_by: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[date | None] = mapped_column(Date)


class Muscle(Base, IdMixin, TimestampMixin):
    __tablename__ = "muscles"

    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    muscle_group: Mapped[str] = mapped_column(Text, nullable=False)


class MovementPattern(Base, IdMixin, TimestampMixin):
    __tablename__ = "movement_patterns"

    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    plane: Mapped[str] = mapped_column(Text, nullable=False)


class Equipment(Base, IdMixin, TimestampMixin):
    __tablename__ = "equipment"

    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)


class Exercise(Base, IdMixin, TimestampMixin):
    """A master exercise (`owner_user_id` null) or a user's own."""

    __tablename__ = "exercises"

    owner_user_id: Mapped[UUID | None] = _fk("users.id", nullable=True)
    user_id = synonym("owner_user_id")  # the name `get_owned_or_404` checks (rule 4)
    canonical_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("exercises.id", ondelete="SET NULL")
    )
    data_source_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str | None] = mapped_column(Text)
    logging_modality: Mapped[str] = mapped_column(Text, nullable=False)
    laterality: Mapped[str] = mapped_column(Text, nullable=False, server_default="bilateral")
    loading_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="bodyweight")
    impact_level: Mapped[str] = mapped_column(Text, nullable=False, server_default="low")
    stability_demand: Mapped[int] = mapped_column(Integer, nullable=False, server_default="2")
    skill_demand: Mapped[int] = mapped_column(Integer, nullable=False, server_default="2")
    beginner_suitable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    heavy_barbell: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    preference_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="10000")
    joint_stress_tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    contraindication_tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    objective_tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    default_rep_min: Mapped[int | None] = mapped_column(Integer)
    default_rep_max: Mapped[int | None] = mapped_column(Integer)
    # cues (max 3), common_mistakes, setup, bracing, notes
    coaching: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    review_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    # How much resistance it can offer (alternatives engine). Null: judged from the equipment.
    resistance_ceiling: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[Any | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(in_set("logging_modality", MODALITIES), name="modality"),
        CheckConstraint(in_set("laterality", ("bilateral", "unilateral")), name="laterality"),
        CheckConstraint(in_set("impact_level", ("low", "high")), name="impact"),
        CheckConstraint(in_set("review_status", ("draft", "reviewed")), name="review_status"),
        CheckConstraint("stability_demand BETWEEN 1 AND 5", name="stability"),
        CheckConstraint(
            in_set("resistance_ceiling", ("high", "medium", "low")), name="resistance_ceiling"
        ),
        CheckConstraint("skill_demand BETWEEN 1 AND 5", name="skill"),
        # Rule 11: a master exercise always names its licensed source.
        CheckConstraint(
            "owner_user_id IS NOT NULL OR (data_source_id IS NOT NULL AND slug IS NOT NULL)",
            name="master_has_source",
        ),
        Index(
            "uq_exercises_master_slug",
            "slug",
            unique=True,
            postgresql_where=text("owner_user_id IS NULL"),
        ),
        Index(
            "uq_exercises_custom_name",
            "owner_user_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("owner_user_id IS NOT NULL AND deleted_at IS NULL"),
        ),
        Index(
            "ix_exercises_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
    )


class ExerciseMuscle(Base):
    __tablename__ = "exercise_muscles"

    exercise_id: Mapped[UUID] = _fk("exercises.id", primary_key=True)
    muscle_id: Mapped[UUID] = _fk("muscles.id", primary_key=True)
    activation: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        CheckConstraint("activation > 0 AND activation <= 1", name="activation"),
        CheckConstraint(in_set("role", ("primary", "secondary")), name="role"),
    )


class ExercisePattern(Base):
    __tablename__ = "exercise_patterns"

    exercise_id: Mapped[UUID] = _fk("exercises.id", primary_key=True)
    pattern_id: Mapped[UUID] = _fk("movement_patterns.id", primary_key=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    __table_args__ = (
        Index(
            "uq_exercise_patterns_primary",
            "exercise_id",
            unique=True,
            postgresql_where=text("is_primary"),
        ),
    )


class ExerciseEquipment(Base):
    """OR within an `option_group`, AND across groups. No rows means no equipment needed."""

    __tablename__ = "exercise_equipment"

    exercise_id: Mapped[UUID] = _fk("exercises.id", primary_key=True)
    equipment_id: Mapped[UUID] = _fk("equipment.id", primary_key=True)
    option_group: Mapped[int] = mapped_column(Integer, primary_key=True)


class ExerciseRelation(Base):
    __tablename__ = "exercise_relations"

    from_exercise_id: Mapped[UUID] = _fk("exercises.id", primary_key=True)
    to_exercise_id: Mapped[UUID] = _fk("exercises.id", primary_key=True)
    relation: Mapped[str] = mapped_column(Text, primary_key=True)

    __table_args__ = (
        CheckConstraint(in_set("relation", ("regression", "progression")), name="relation"),
        CheckConstraint("from_exercise_id <> to_exercise_id", name="not_self"),
    )


class ExerciseFavourite(Base):
    __tablename__ = "exercise_favourites"

    user_id: Mapped[UUID] = _fk("users.id", primary_key=True)
    exercise_id: Mapped[UUID] = _fk("exercises.id", primary_key=True)
    sentiment: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        CheckConstraint(in_set("sentiment", ("favourite", "dislike")), name="sentiment"),
    )


class ExerciseEquivalency(Base, IdMixin, TimestampMixin):
    """A curated swap. Reviewed pairs outrank computed scores (build plan §5.3 #4)."""

    __tablename__ = "exercise_equivalencies"

    original_exercise_id: Mapped[UUID] = _fk("exercises.id", nullable=False)
    alternative_exercise_id: Mapped[UUID] = _fk("exercises.id", nullable=False)
    fidelity: Mapped[str] = mapped_column(Text, nullable=False)
    differences: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    data_source_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="RESTRICT"), nullable=False
    )
    reviewed_by: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint(in_set("fidelity", FIDELITIES), name="fidelity"),
        CheckConstraint("original_exercise_id <> alternative_exercise_id", name="not_self"),
        CheckConstraint("(reviewed_by IS NULL) = (reviewed_at IS NULL)", name="review_pair"),
        Index(
            "uq_exercise_equivalencies_pair",
            "original_exercise_id",
            "alternative_exercise_id",
            unique=True,
        ),
    )


class UserEquipment(Base):
    """What the user has and how usable it is (ADR 0013)."""

    __tablename__ = "user_equipment"

    user_id: Mapped[UUID] = _fk("users.id", primary_key=True)
    equipment_id: Mapped[UUID] = _fk("equipment.id", primary_key=True)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default="available")
    inventory: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    __table_args__ = (CheckConstraint(in_set("state", EQUIPMENT_STATES), name="state"),)


class UserEquipmentState(Base, IdMixin, TimestampMixin):
    """ "Not accessible today": a per-day override of the equipment profile."""

    __tablename__ = "user_equipment_state"

    user_id: Mapped[UUID] = _fk("users.id", nullable=False)
    equipment_id: Mapped[UUID] = _fk("equipment.id", nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    workout_session_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("workout_sessions.id", ondelete="SET NULL")
    )

    __table_args__ = (
        Index(
            "uq_user_equipment_state_day",
            "user_id",
            "equipment_id",
            "local_date",
            unique=True,
        ),
    )
