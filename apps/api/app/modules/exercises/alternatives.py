"""`POST /exercises/alternatives`: gather the person's context and run the pure engine."""

from dataclasses import replace
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ExerciseEquivalency,
    ExerciseFavourite,
    ExerciseRelation,
    ExerciseSession,
    WorkoutSession,
)
from app.deps import get_owned_or_404
from app.domain import alternatives as engine
from app.domain.planner import ExerciseInfo
from app.errors import not_found
from app.modules.equipment import service as equipment
from app.modules.exercises import repo
from app.modules.exercises.schemas import (
    Alternative,
    AlternativesRequest,
    AlternativesResponse,
    ExerciseSummary,
    ScoreComponent,
)
from app.modules.exercises.service import summaries
from app.modules.programs.service import athlete_for
from app.science import get_science_defaults

ENGINE_VERSION = "alternatives-1"


async def _context(
    session: AsyncSession, user_id: UUID, body: AlternativesRequest
) -> engine.Context:
    cfg = get_science_defaults()
    athlete, _ = await athlete_for(session, user_id, cfg)
    if body.workout_session_id:
        workout = await get_owned_or_404(session, WorkoutSession, body.workout_session_id, user_id)
        day = workout.local_date
    else:
        day = await equipment.user_today(session, user_id)
    usable, limited = await equipment.usable_now(session, user_id, day, body.unavailable_equipment)
    sentiments = await session.execute(
        select(ExerciseFavourite.exercise_id, ExerciseFavourite.sentiment).where(
            ExerciseFavourite.user_id == user_id
        )
    )
    liked: set[str] = set()
    disliked: set[str] = set()
    for exercise_id, sentiment in sentiments:
        (liked if sentiment == "favourite" else disliked).add(str(exercise_id))
    performed = await session.execute(
        select(ExerciseSession.performed_exercise_id)
        .where(ExerciseSession.user_id == user_id)
        .distinct()
    )
    return engine.Context(
        athlete=replace(athlete, equipment=usable),
        limited=limited,
        favourites=frozenset(liked),
        dislikes=frozenset(disliked),
        performed=frozenset(str(i) for i in performed.scalars()),
    )


async def _curated(session: AsyncSession, original: UUID) -> dict[str, engine.Curated]:
    rows = await session.execute(
        select(ExerciseEquivalency).where(ExerciseEquivalency.original_exercise_id == original)
    )
    return {
        str(r.alternative_exercise_id): engine.Curated(
            r.fidelity, tuple(r.differences), reviewed=r.reviewed_by is not None
        )
        for r in rows.scalars()
    }


async def _related(
    session: AsyncSession, original: UUID, by_id: dict[str, ExerciseInfo]
) -> dict[str, list[ExerciseInfo]]:
    rows = await session.execute(
        select(ExerciseRelation.relation, ExerciseRelation.to_exercise_id).where(
            ExerciseRelation.from_exercise_id == original
        )
    )
    out: dict[str, list[ExerciseInfo]] = {"regression": [], "progression": []}
    for relation, other in rows:
        if str(other) in by_id:
            out[relation].append(by_id[str(other)])
    return out


async def alternatives(
    session: AsyncSession, user_id: UUID, body: AlternativesRequest
) -> AlternativesResponse:
    exercises = await repo.planner_exercises(session, user_id)
    by_id = {e.id: e for e in exercises}
    original = by_id.get(str(body.exercise_id))
    if original is None:
        not_found()
    ctx = await _context(session, user_id, body)
    related = await _related(session, body.exercise_id, by_id)
    result = engine.find(
        original,
        exercises,
        ctx,
        get_science_defaults(),
        curated=await _curated(session, body.exercise_id),
        regressions=related["regression"],
        progressions=related["progression"],
        limit=body.limit,
    )
    wanted = [m.exercise.id for m in result.matches]
    for extra in (result.regression, result.progression):
        if extra:
            wanted.append(extra.id)
    rows = await repo.visible_rows(session, user_id, [UUID(i) for i in wanted])
    summary: dict[str, ExerciseSummary] = {
        str(s.id): s for s in await summaries(session, user_id, rows)
    }
    return AlternativesResponse(
        status=result.status,
        alternatives=[
            Alternative(
                exercise=summary[m.exercise.id],
                fidelity=m.fidelity,
                score=m.score,
                differences=list(m.differences),
                explanation=m.explanation,
                components=[
                    ScoreComponent(component=c.name, score=c.score, weight=c.weight)
                    for c in m.components
                ],
                expert_reviewed=m.expert_reviewed,
            )
            for m in result.matches
        ],
        closest_regression=summary.get(result.regression.id) if result.regression else None,
        closest_progression=summary.get(result.progression.id) if result.progression else None,
        excluded_count=result.excluded_count,
        engine_version=ENGINE_VERSION,
    )
