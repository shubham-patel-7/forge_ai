"""Queries for exercises. Every read goes through `visible_to`, so nobody sees another
user's exercises, and unreviewed content never leaves local and test environments."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import (
    NOW_STATES,
    Equipment,
    Exercise,
    ExerciseEquipment,
    ExerciseFavourite,
    ExerciseMuscle,
    ExercisePattern,
    MovementPattern,
    Muscle,
    UserEquipment,
)
from app.domain.alternatives import default_ceiling, load_profile
from app.domain.planner import ExerciseInfo


def visible_to(user_id: UUID) -> ColumnElement[bool]:
    master: ColumnElement[bool] = Exercise.owner_user_id.is_(None)
    if get_settings().environment not in ("local", "test"):
        master = and_(master, Exercise.review_status == "reviewed")
    return and_(Exercise.deleted_at.is_(None), or_(master, Exercise.owner_user_id == user_id))


def doable_with(user_id: UUID) -> ColumnElement[bool]:
    """True when every equipment group of the exercise has at least one owned option."""
    owned = select(UserEquipment.equipment_id).where(
        UserEquipment.user_id == user_id, UserEquipment.state.in_(NOW_STATES)
    )
    missing_group = (
        select(ExerciseEquipment.option_group)
        .where(ExerciseEquipment.exercise_id == Exercise.id)
        .group_by(ExerciseEquipment.option_group)
        .having(func.count().filter(ExerciseEquipment.equipment_id.in_(owned)) == 0)
        .correlate(Exercise)
    )
    return ~exists(missing_group)


@dataclass
class Details:
    """The linked rows of one exercise."""

    muscles: list[tuple[str, float, str]] = field(default_factory=list)
    patterns: list[str] = field(default_factory=list)  # primary first
    equipment: dict[int, list[str]] = field(default_factory=dict)  # option group -> slugs
    categories: dict[str, str] = field(default_factory=dict)  # equipment slug -> category
    favourite: bool = False

    @property
    def equipment_slugs(self) -> list[str]:
        return [slug for group in sorted(self.equipment) for slug in sorted(self.equipment[group])]


async def details(session: AsyncSession, ids: Iterable[UUID], user_id: UUID) -> dict[UUID, Details]:
    out = {i: Details() for i in ids}
    if not out:
        return out
    muscles = await session.execute(
        select(
            ExerciseMuscle.exercise_id, Muscle.slug, ExerciseMuscle.activation, ExerciseMuscle.role
        )
        .join(Muscle, Muscle.id == ExerciseMuscle.muscle_id)
        .where(ExerciseMuscle.exercise_id.in_(out))
        .order_by(ExerciseMuscle.activation.desc(), Muscle.slug)
    )
    for exercise_id, slug, activation, role in muscles:
        out[exercise_id].muscles.append((slug, float(activation), role))
    patterns = await session.execute(
        select(ExercisePattern.exercise_id, MovementPattern.slug)
        .join(MovementPattern, MovementPattern.id == ExercisePattern.pattern_id)
        .where(ExercisePattern.exercise_id.in_(out))
        .order_by(ExercisePattern.is_primary.desc())
    )
    for exercise_id, slug in patterns:
        out[exercise_id].patterns.append(slug)
    equipment = await session.execute(
        select(
            ExerciseEquipment.exercise_id,
            ExerciseEquipment.option_group,
            Equipment.slug,
            Equipment.category,
        )
        .join(Equipment, Equipment.id == ExerciseEquipment.equipment_id)
        .where(ExerciseEquipment.exercise_id.in_(out))
    )
    for exercise_id, group, slug, category in equipment:
        out[exercise_id].equipment.setdefault(group, []).append(slug)
        out[exercise_id].categories[slug] = category
    favourites = await session.execute(
        select(ExerciseFavourite.exercise_id).where(
            ExerciseFavourite.user_id == user_id,
            ExerciseFavourite.sentiment == "favourite",
            ExerciseFavourite.exercise_id.in_(out),
        )
    )
    for (exercise_id,) in favourites:
        out[exercise_id].favourite = True
    return out


async def visible_rows(
    session: AsyncSession, user_id: UUID, ids: Iterable[UUID] | None = None
) -> list[Exercise]:
    stmt = select(Exercise).where(visible_to(user_id))
    if ids is not None:
        stmt = stmt.where(Exercise.id.in_(list(ids)))
    return list((await session.execute(stmt)).scalars())


def planner_info(row: Exercise, found: Details) -> ExerciseInfo:
    groups = tuple(frozenset(found.equipment[g]) for g in sorted(found.equipment))
    profile = load_profile(row.logging_modality, groups, found.categories)
    return ExerciseInfo(
        id=str(row.id),
        name=row.name,
        pattern=found.patterns[0],
        modality=row.logging_modality,
        muscles={slug: activation for slug, activation, _ in found.muscles},
        equipment=groups,
        high_impact=row.impact_level == "high",
        skill=row.skill_demand,
        beginner=row.beginner_suitable,
        contraindications=frozenset(row.contraindication_tags),
        heavy_barbell=row.heavy_barbell,
        order=row.preference_order,
        auto=row.owner_user_id is None,
        unilateral=row.laterality == "unilateral",
        profile=profile,
        ceiling=row.resistance_ceiling or default_ceiling(profile),
    )


async def planner_exercises(session: AsyncSession, user_id: UUID) -> list[ExerciseInfo]:
    rows = await visible_rows(session, user_id)
    found = await details(session, [r.id for r in rows], user_id)
    return [planner_info(r, found[r.id]) for r in rows]
