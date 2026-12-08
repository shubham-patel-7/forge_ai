"""Progressive overload recommendations, personal records and analytics (M5, ADR 0014)."""

import base64
import json
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import select, tuple_

from app.common.schemas import ApiModel, Cursor, LabelledValue, Limit, Page
from app.db.models import ExerciseSession, ProgressionHistory
from app.db.models import PersonalRecord as RecordRow
from app.deps import CurrentUser, SessionDep, current_user
from app.domain import progression as pg
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError
from app.modules.equipment.service import user_today
from app.modules.progression import service
from app.science import get_science_defaults

router = APIRouter(tags=["progression"], dependencies=[Depends(current_user)])
ScienceDep = Annotated[ScienceDefaults, Depends(get_science_defaults)]
Weeks = Annotated[int, Query(ge=1, le=104)]

Action = Literal[
    "increase",
    "hold",
    "reduce",
    "add_reps",
    "change_sets",
    "deload_flag",
    "blocked_pain",
    "insufficient_data",
]


class Evidence(ApiModel):
    name: str
    value: float | int | str | None


class Recommendation(ApiModel):
    id: UUID | None = Field(description="Null when there is no stored recommendation yet")
    exercise_id: UUID
    action: Action
    new_load_kg: float | None
    new_reps: int | None
    new_sets: int | None
    new_duration_s: int | None
    reason_code: str
    reason: str = Field(description="Generated from reason_code + evidence, never free LLM text")
    evidence: list[Evidence]
    confidence: Literal["low", "medium", "high"]
    method: Literal["double_progression", "linear", "rir_based", "modality_specific"]
    engine_version: str
    created_at: datetime | None


class PersonalRecord(ApiModel):
    exercise_id: UUID
    exercise_name: str
    record_type: Literal["e1rm", "load", "reps_at_load", "time_at_distance", "jump_height"]
    value: LabelledValue
    distance_m: float | None
    confidence: Literal["low", "medium", "high"]
    achieved_on: date
    set_log_id: UUID
    workout_session_id: UUID


class SeriesPoint(ApiModel):
    local_date: date
    value: float


class StrengthSeries(ApiModel):
    exercise_id: UUID
    metric: Literal["e1rm_kg", "top_set_load_kg"]
    formula_name: str | None
    formula_version: str | None
    points: list[SeriesPoint]


class VolumeSeries(ApiModel):
    muscle_group: str
    unit: Literal["hard_sets", "kg", "contacts", "metres"]
    weekly: list[SeriesPoint]
    max_auto_suggested: float | None = Field(description="Safety rail, shown as a reference line")


class Consistency(ApiModel):
    weeks: list[SeriesPoint] = Field(description="Sessions completed per week")
    planned_per_week: int | None
    adherence_pct: float | None


def _out(row: ProgressionHistory) -> Recommendation:
    return Recommendation(
        id=row.id,
        exercise_id=row.exercise_id,
        action=row.action,
        new_load_kg=float(row.new_load_kg) if row.new_load_kg is not None else None,
        new_reps=row.new_reps,
        new_sets=row.new_sets,
        new_duration_s=row.new_duration_s,
        reason_code=row.reason_code,
        reason=service.explain(row),
        evidence=[Evidence.model_validate(e) for e in row.evidence],
        confidence=row.confidence,
        method=row.method,
        engine_version=row.engine_version,
        created_at=row.created_at,
    )


def _none_yet(exercise_id: UUID) -> Recommendation:
    method = "double_progression"
    rec = pg.Recommendation("insufficient_data", "insufficient_data", method, "low")
    return Recommendation(
        id=None,
        exercise_id=exercise_id,
        action="insufficient_data",
        new_load_kg=None,
        new_reps=None,
        new_sets=None,
        new_duration_s=None,
        reason_code=rec.reason_code,
        reason=pg.explain(rec),
        evidence=[],
        confidence="low",
        method=method,
        engine_version=pg.ENGINE_VERSION,
        created_at=None,
    )


@router.get(
    "/progression/recommendations",
    response_model=list[Recommendation],
    summary="Next-session recommendation per exercise, with reason and evidence",
    description="Made when a workout is completed. Exercises never logged return "
    "`insufficient_data`. Works for any exercise you can see.",
)
async def recommendations(
    ctx: CurrentUser,
    session: SessionDep,
    exercise_id: Annotated[list[UUID], Query(min_length=1, max_length=50)],
) -> list[Recommendation]:
    found = await service.latest(session, ctx.user_id, exercise_id)
    return [_out(found[e]) if e in found else _none_yet(e) for e in dict.fromkeys(exercise_id)]


@router.get(
    "/progression/history", response_model=Page[Recommendation], summary="Past recommendations"
)
async def progression_history(
    ctx: CurrentUser,
    session: SessionDep,
    exercise_id: UUID | None = None,
    cursor: Cursor = None,
    limit: Limit = 30,
) -> Page[Recommendation]:
    stmt = select(ProgressionHistory).where(ProgressionHistory.user_id == ctx.user_id)
    if exercise_id is not None:
        stmt = stmt.where(ProgressionHistory.exercise_id == exercise_id)
    if cursor:
        try:
            at, ident = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            stmt = stmt.where(
                tuple_(ProgressionHistory.created_at, ProgressionHistory.id)
                < tuple_(datetime.fromisoformat(at), UUID(ident))
            )
        except (ValueError, TypeError):
            raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None
    order = (ProgressionHistory.created_at.desc(), ProgressionHistory.id.desc())
    rows = list((await session.execute(stmt.order_by(*order).limit(limit + 1))).scalars())
    nxt = None
    if len(rows) > limit:
        last = rows[limit - 1]
        raw = json.dumps([last.created_at.isoformat(), str(last.id)])
        nxt = base64.urlsafe_b64encode(raw.encode()).decode()
    return Page[Recommendation](items=[_out(r) for r in rows[:limit]], next_cursor=nxt)


@router.get(
    "/progression/records",
    response_model=list[PersonalRecord],
    summary="Personal records",
    description="Without filters: your current best of each kind per exercise. With "
    "`workout_session_id`: the records set in that workout.",
)
async def records(
    ctx: CurrentUser,
    session: SessionDep,
    exercise_id: UUID | None = None,
    workout_session_id: UUID | None = None,
) -> list[PersonalRecord]:

    stmt = (
        select(RecordRow, ExerciseSession.workout_session_id)
        .join(ExerciseSession, ExerciseSession.id == RecordRow.exercise_session_id)
        .where(RecordRow.user_id == ctx.user_id)
        .order_by(RecordRow.achieved_on, RecordRow.created_at)
    )
    if exercise_id is not None:
        stmt = stmt.where(RecordRow.exercise_id == exercise_id)
    if workout_session_id is not None:
        await service.owned_workout_or_404(session, ctx.user_id, workout_session_id)
        stmt = stmt.where(ExerciseSession.workout_session_id == workout_session_id)
    rows = (await session.execute(stmt)).all()
    if workout_session_id is None:  # each new record beat the last, so the latest is the best
        latest: dict[tuple[UUID, str], Any] = {}
        for r, w in rows:
            distance = float(r.distance_m) if r.distance_m is not None else None
            latest[(r.exercise_id, pg.record_key(r.record_type, distance))] = (r, w)
        rows = list(latest.values())
    found = await service.lifts(session, ctx.user_id, {r.exercise_id for r, _ in rows})
    names = {k: name for k, (_, name) in found.items()}
    return [
        PersonalRecord(
            exercise_id=r.exercise_id,
            exercise_name=names.get(r.exercise_id, ""),
            record_type=r.record_type,
            value=LabelledValue(
                value=float(r.value),
                unit=_UNITS[r.record_type],
                source="estimated" if r.record_type == "e1rm" else "measured",
                formula_name=r.formula_name,
                formula_version=r.formula_version,
            ),
            distance_m=float(r.distance_m) if r.distance_m is not None else None,
            confidence=r.confidence,
            achieved_on=r.achieved_on,
            set_log_id=r.set_log_id,
            workout_session_id=w,
        )
        for r, w in rows
    ]


_UNITS = {
    "e1rm": "kg",
    "load": "kg",
    "reps_at_load": "reps",
    "time_at_distance": "s",
    "jump_height": "cm",
}


async def _since(session: SessionDep, user_id: UUID, weeks: int) -> date:
    today = await user_today(session, user_id)
    return service.week_start(today) - timedelta(weeks=weeks - 1)


@router.get("/analytics/strength", response_model=StrengthSeries, summary="Strength trend")
async def strength(
    ctx: CurrentUser, session: SessionDep, cfg: ScienceDep, exercise_id: UUID, weeks: Weeks = 12
) -> StrengthSeries:
    await service.visible_exercise_or_404(session, ctx.user_id, exercise_id)
    since = await _since(session, ctx.user_id, weeks)
    points = await service.strength_points(session, ctx.user_id, exercise_id, since, cfg)
    return StrengthSeries(
        exercise_id=exercise_id,
        metric="e1rm_kg",
        formula_name=pg.E1RM_FORMULA[0],
        formula_version=pg.E1RM_FORMULA[1],
        points=[SeriesPoint(local_date=d, value=v) for d, v in points],
    )


@router.get(
    "/analytics/volume",
    response_model=list[VolumeSeries],
    summary="Weekly volume per muscle",
    description="Hard sets are completed working sets within about 0-4 reps in reserve; sets "
    "logged without an effort count as hard. Secondary muscles count half. Jumps are counted "
    "in ground contacts and sprints in metres. Warm-ups never count.",
)
async def volume(
    ctx: CurrentUser, session: SessionDep, cfg: ScienceDep, weeks: Weeks = 12
) -> list[VolumeSeries]:
    since = await _since(session, ctx.user_id, weeks)
    found = await service.volume(session, ctx.user_id, since, cfg)
    cap = cfg.rail("max_weekly_hard_sets_per_muscle")
    return [
        VolumeSeries(
            muscle_group=muscle,
            unit=unit,
            weekly=[
                SeriesPoint(local_date=d, value=round(v, 1)) for d, v in sorted(by_week.items())
            ],
            max_auto_suggested=cap if unit == "hard_sets" else None,
        )
        for (muscle, unit), by_week in sorted(found.items())
    ]


@router.get("/analytics/consistency", response_model=Consistency, summary="Training consistency")
async def consistency(ctx: CurrentUser, session: SessionDep, weeks: Weeks = 12) -> Consistency:
    since = await _since(session, ctx.user_id, weeks)
    counts = await service.sessions_per_week(session, ctx.user_id, since)
    plan = await service.planned_per_week(session, ctx.user_id)
    series = [since + timedelta(weeks=i) for i in range(weeks)]
    planned, adherence = None, None
    if plan:
        planned, activated = plan
        # Only weeks the plan has been running count: a new plan must not start at 0%.
        first = service.week_start(activated) if activated else since
        active = [w for w in series if w >= first]
        done = sum(min(counts.get(w, 0), planned) for w in active)
        adherence = round(100 * done / (planned * len(active)), 1) if active else None
    return Consistency(
        weeks=[SeriesPoint(local_date=w, value=counts.get(w, 0)) for w in series],
        planned_per_week=planned,
        adherence_pct=adherence,
    )
