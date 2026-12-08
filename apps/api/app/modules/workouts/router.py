"""Live workout tracking and offline sync (ADR 0003)."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.common.schemas import Cursor, Limit, Page
from app.deps import CurrentUser, SessionDep, current_user
from app.domain.science_config import ScienceDefaults
from app.errors import ErrorResponse
from app.modules.programs import service as programs
from app.modules.progression import service as progression
from app.modules.workouts import service
from app.modules.workouts.schemas import (
    CompleteWorkoutRequest,
    LastPerformance,
    SetOpsRequest,
    SetOpsResponse,
    StartWorkoutRequest,
    TodayWorkout,
    WorkoutSession,
    WorkoutSummary,
)
from app.science import get_science_defaults

ScienceDep = Annotated[ScienceDefaults, Depends(get_science_defaults)]
router = APIRouter(prefix="/workouts", tags=["workouts"], dependencies=[Depends(current_user)])


@router.get(
    "/today", response_model=TodayWorkout, summary="Today's planned day, rest and play included"
)
async def today(
    local_date: date,
    timezone: str,
    ctx: CurrentUser,
    session: SessionDep,
    cfg: ScienceDep,
) -> TodayWorkout:
    day, week, phase, flags, kind = await programs.today(session, ctx.user_id, cfg, local_date)
    return TodayWorkout(
        local_date=local_date,
        kind=kind,
        day=day,
        week_number=week,
        phase_name=phase,
        spacing_flags=flags,
        active_session_id=live.id
        if (live := await service.live_session(session, ctx.user_id))
        else None,
        readiness=await progression.readiness_today(session, ctx.user_id, local_date, cfg),
    )


@router.post(
    "/start",
    response_model=WorkoutSession,
    status_code=201,
    summary="Start a session and snapshot the prescription",
    responses={409: {"model": ErrorResponse, "description": "Another session is already active"}},
)
async def start_workout(
    body: StartWorkoutRequest, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> WorkoutSession:
    return await service.start(session, ctx.user_id, cfg, body)


@router.get(
    "/active", response_model=WorkoutSession | None, summary="The one active session, if any"
)
async def active_workout(ctx: CurrentUser, session: SessionDep) -> WorkoutSession | None:
    return await service.active(session, ctx.user_id)


@router.post(
    "/sets",
    response_model=SetOpsResponse,
    summary="Apply an ordered batch of idempotent operations from the client outbox",
)
async def apply_set_operations(
    body: SetOpsRequest, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> SetOpsResponse:
    return await service.apply_operations(session, ctx.user_id, cfg, body.operations)


@router.get("/history", response_model=Page[WorkoutSummary], summary="Past sessions, newest first")
async def history(
    ctx: CurrentUser, session: SessionDep, cursor: Cursor = None, limit: Limit = 30
) -> Page[WorkoutSummary]:
    items, next_cursor = await service.history(session, ctx.user_id, cursor, limit)
    return Page[WorkoutSummary](items=items, next_cursor=next_cursor)


@router.get(
    "/last-performance",
    response_model=list[LastPerformance],
    summary="The latest finished session's working sets for each exercise",
)
async def last_performance(
    ctx: CurrentUser,
    session: SessionDep,
    exercise_ids: Annotated[list[UUID], Query(max_length=40)],
) -> list[LastPerformance]:
    return await service.last_performance(session, ctx.user_id, exercise_ids)


@router.get(
    "/{session_id}", response_model=WorkoutSession, summary="One session as it was performed"
)
async def get_workout(session_id: UUID, ctx: CurrentUser, session: SessionDep) -> WorkoutSession:
    return await service.get(session, ctx.user_id, session_id)


@router.post("/{session_id}/complete", response_model=WorkoutSession, summary="Finish a session")
async def complete_workout(
    session_id: UUID,
    body: CompleteWorkoutRequest,
    ctx: CurrentUser,
    session: SessionDep,
    cfg: ScienceDep,
) -> WorkoutSession:
    return await service.complete(session, ctx.user_id, cfg, session_id, body)
