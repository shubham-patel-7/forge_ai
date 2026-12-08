"""Exercise search, detail, custom exercises and favourites."""

import base64
import json
from uuid import UUID

from sqlalchemy import delete, exists, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.ids import uuid7
from app.common.time import utcnow
from app.db.models import (
    DataSource,
    Equipment,
    Exercise,
    ExerciseEquipment,
    ExerciseFavourite,
    ExerciseMuscle,
    ExercisePattern,
    ExerciseRelation,
    MovementPattern,
    Muscle,
)
from app.deps import get_owned_or_404
from app.errors import ApiError, not_found
from app.modules.exercises import repo
from app.modules.exercises.schemas import (
    Exercise as ExerciseOut,
)
from app.modules.exercises.schemas import (
    ExerciseCreate,
    ExerciseSummary,
    ExerciseUpdate,
    MuscleActivation,
)
from app.science import get_science_defaults


def summary(row: Exercise, found: repo.Details) -> ExerciseSummary:
    custom = row.owner_user_id is not None
    return ExerciseSummary(
        id=row.id,
        name=row.name,
        logging_modality=row.logging_modality,
        primary_pattern=found.patterns[0],
        primary_muscles=[slug for slug, _, role in found.muscles if role == "primary"],
        equipment=found.equipment_slugs,
        beginner_suitable=row.beginner_suitable,
        is_custom=custom,
        is_favourite=found.favourite,
        review_status="custom" if custom else row.review_status,
        rir_floor=get_science_defaults().rail("min_rir_heavy_barbell_without_spotter")
        if row.heavy_barbell
        else 0,
    )


async def summaries(
    session: AsyncSession, user_id: UUID, rows: list[Exercise]
) -> list[ExerciseSummary]:
    found = await repo.details(session, [r.id for r in rows], user_id)
    return [summary(r, found[r.id]) for r in rows]


async def _visible_or_404(session: AsyncSession, user_id: UUID, exercise_id: UUID) -> Exercise:
    rows = await repo.visible_rows(session, user_id, [exercise_id])
    if not rows:
        not_found()
    return rows[0]


async def detail(session: AsyncSession, user_id: UUID, exercise_id: UUID) -> ExerciseOut:
    row = await _visible_or_404(session, user_id, exercise_id)
    found = (await repo.details(session, [row.id], user_id))[row.id]
    relations = await session.execute(
        select(ExerciseRelation.relation, ExerciseRelation.to_exercise_id)
        .join(Exercise, Exercise.id == ExerciseRelation.to_exercise_id)
        .where(ExerciseRelation.from_exercise_id == row.id, repo.visible_to(user_id))
    )
    related: dict[str, list[UUID]] = {"regression": [], "progression": []}
    for relation, other in relations:
        related[relation].append(other)
    source = await session.get(DataSource, row.data_source_id) if row.data_source_id else None
    rep_range = None
    if row.default_rep_min and row.default_rep_max:
        rep_range = (row.default_rep_min, row.default_rep_max)
    return ExerciseOut(
        **summary(row, found).model_dump(),
        canonical_id=row.canonical_id,
        laterality=row.laterality,
        loading_type=row.loading_type,
        impact_level=row.impact_level,
        stability_demand=row.stability_demand,
        skill_demand=row.skill_demand,
        muscles=[MuscleActivation(muscle=m, activation=a, role=r) for m, a, r in found.muscles],
        patterns=found.patterns,
        joint_stress_tags=row.joint_stress_tags,
        contraindication_tags=row.contraindication_tags,
        objective_tags=row.objective_tags,
        default_rep_range=rep_range,
        cues=row.coaching.get("cues", []),
        common_mistakes=row.coaching.get("common_mistakes", []),
        setup=row.coaching.get("setup") or row.coaching.get("notes"),
        bracing=row.coaching.get("bracing"),
        regressions=related["regression"],
        progressions=related["progression"],
        media=[],  # no licensed or self-produced media exists yet
        data_source=source.name if source else None,
        attribution=source.attribution_text if source else None,
    )


def _encode(row: Exercise) -> str:
    return base64.urlsafe_b64encode(json.dumps([row.name.lower(), str(row.id)]).encode()).decode()


def _decode(cursor: str) -> tuple[str, UUID]:
    try:
        name, ident = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return str(name), UUID(ident)
    except (ValueError, TypeError):
        raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None


async def search(
    session: AsyncSession,
    user_id: UUID,
    *,
    q: str | None,
    muscle: str | None,
    pattern: str | None,
    equipment: str | None,
    modality: str | None,
    available_only: bool,
    favourites_only: bool,
    cursor: str | None,
    limit: int,
) -> tuple[list[ExerciseSummary], str | None]:
    stmt = select(Exercise).where(repo.visible_to(user_id))
    if q and q.strip():
        term = q.strip()
        like = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        # Trigram similarity makes a small typo still find the exercise.
        stmt = stmt.where(
            or_(
                Exercise.name.ilike(f"%{like}%", escape="\\"),
                func.word_similarity(term, Exercise.name) > 0.45,
            )
        )
    if muscle:
        stmt = stmt.where(
            exists().where(
                ExerciseMuscle.exercise_id == Exercise.id,
                ExerciseMuscle.muscle_id == Muscle.id,
                Muscle.slug == muscle,
            )
        )
    if pattern:
        stmt = stmt.where(
            exists().where(
                ExercisePattern.exercise_id == Exercise.id,
                ExercisePattern.pattern_id == MovementPattern.id,
                MovementPattern.slug == pattern,
            )
        )
    if equipment:
        stmt = stmt.where(
            exists().where(
                ExerciseEquipment.exercise_id == Exercise.id,
                ExerciseEquipment.equipment_id == Equipment.id,
                Equipment.slug == equipment,
            )
        )
    if modality:
        stmt = stmt.where(Exercise.logging_modality == modality)
    if available_only:
        stmt = stmt.where(repo.doable_with(user_id))
    if favourites_only:
        stmt = stmt.where(
            exists().where(
                ExerciseFavourite.exercise_id == Exercise.id,
                ExerciseFavourite.user_id == user_id,
                ExerciseFavourite.sentiment == "favourite",
            )
        )
    order = (func.lower(Exercise.name), Exercise.id)
    if cursor:
        stmt = stmt.where(tuple_(*order) > tuple_(*_decode(cursor)))
    rows = list((await session.execute(stmt.order_by(*order).limit(limit + 1))).scalars())
    next_cursor = _encode(rows[limit - 1]) if len(rows) > limit else None
    return await summaries(session, user_id, rows[:limit]), next_cursor


async def _lookup(
    session: AsyncSession,
    model: type[Muscle] | type[Equipment] | type[MovementPattern],
    slugs: list[str],
    what: str,
) -> dict[str, UUID]:
    rows = await session.execute(select(model.slug, model.id).where(model.slug.in_(slugs)))
    found: dict[str, UUID] = {slug: ident for slug, ident in rows}
    unknown = sorted(set(slugs) - set(found))
    if unknown:
        raise ApiError(422, f"unknown_{what}", f"Unknown {what}: {', '.join(unknown)}.")
    return found


async def _set_links(
    session: AsyncSession,
    exercise_id: UUID,
    muscles: list[MuscleActivation] | None,
    equipment: list[str] | None,
) -> None:
    if muscles is not None:
        if not muscles or len({m.muscle for m in muscles}) != len(muscles):
            raise ApiError(422, "invalid_muscles", "List each muscle once, at least one.")
        ids = await _lookup(session, Muscle, [m.muscle for m in muscles], "muscle")
        await session.execute(
            delete(ExerciseMuscle).where(ExerciseMuscle.exercise_id == exercise_id)
        )
        session.add_all(
            ExerciseMuscle(
                exercise_id=exercise_id,
                muscle_id=ids[m.muscle],
                activation=m.activation,
                role=m.role,
            )
            for m in muscles
        )
    if equipment is not None:
        ids = await _lookup(session, Equipment, equipment, "equipment")
        await session.execute(
            delete(ExerciseEquipment).where(ExerciseEquipment.exercise_id == exercise_id)
        )
        session.add_all(
            ExerciseEquipment(exercise_id=exercise_id, equipment_id=ids[slug], option_group=i)
            for i, slug in enumerate(dict.fromkeys(equipment))
        )


async def _reject_duplicate(
    session: AsyncSession, user_id: UUID, name: str, ignore: UUID | None = None
) -> None:
    rows = await session.execute(
        select(Exercise.id, Exercise.owner_user_id).where(
            repo.visible_to(user_id), func.lower(Exercise.name) == name.strip().lower()
        )
    )
    for ident, owner in rows:
        if ident == ignore:
            continue
        raise ApiError(
            409,
            "duplicate_exercise",
            "An exercise with this name already exists."
            if owner
            else "The library already has this exercise. Use it instead of a copy.",
            {"exercise_id": str(ident)},
        )


async def create(session: AsyncSession, user_id: UUID, body: ExerciseCreate) -> ExerciseOut:
    if body.id and (existing := await session.get(Exercise, body.id)):
        if existing.owner_user_id == user_id and existing.deleted_at is None:
            return await detail(session, user_id, existing.id)  # a retried create
        raise ApiError(409, "id_conflict", "That id is already in use.")
    await _reject_duplicate(session, user_id, body.name)
    if body.canonical_id:
        canonical = await _visible_or_404(session, user_id, body.canonical_id)
        if canonical.owner_user_id is not None:
            raise ApiError(422, "invalid_canonical", "Link to a library exercise.")
    patterns = await _lookup(session, MovementPattern, [body.primary_pattern], "pattern")
    row = Exercise(
        id=body.id or uuid7(),
        owner_user_id=user_id,
        canonical_id=body.canonical_id,
        name=body.name.strip(),
        logging_modality=body.logging_modality,
        laterality=body.laterality,
        loading_type="external_load" if body.equipment else "bodyweight",
        coaching={"notes": body.notes} if body.notes else {},
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise ApiError(409, "duplicate_exercise", "That exercise already exists.") from None
    session.add(
        ExercisePattern(
            exercise_id=row.id, pattern_id=patterns[body.primary_pattern], is_primary=True
        )
    )
    await _set_links(session, row.id, body.muscles, body.equipment)
    await session.commit()
    return await detail(session, user_id, row.id)


async def update(
    session: AsyncSession, user_id: UUID, exercise_id: UUID, body: ExerciseUpdate
) -> ExerciseOut:
    row = await get_owned_or_404(session, Exercise, exercise_id, user_id)
    if body.name is not None:
        await _reject_duplicate(session, user_id, body.name, ignore=row.id)
        row.name = body.name.strip()
    if body.notes is not None:
        row.coaching = {**row.coaching, "notes": body.notes}
    await _set_links(session, row.id, body.muscles, body.equipment)
    row.updated_at = utcnow()
    await session.commit()
    return await detail(session, user_id, row.id)


async def soft_delete(session: AsyncSession, user_id: UUID, exercise_id: UUID) -> None:
    row = await get_owned_or_404(session, Exercise, exercise_id, user_id)
    row.deleted_at = utcnow()
    await session.commit()


async def set_favourite(
    session: AsyncSession, user_id: UUID, exercise_id: UUID, sentiment: str
) -> None:
    await _visible_or_404(session, user_id, exercise_id)
    stmt = insert(ExerciseFavourite).values(
        user_id=user_id, exercise_id=exercise_id, sentiment=sentiment
    )
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "exercise_id"], set_={"sentiment": sentiment}
        )
    )
    await session.commit()


async def clear_favourite(session: AsyncSession, user_id: UUID, exercise_id: UUID) -> None:
    await session.execute(
        delete(ExerciseFavourite).where(
            ExerciseFavourite.user_id == user_id, ExerciseFavourite.exercise_id == exercise_id
        )
    )
    await session.commit()
