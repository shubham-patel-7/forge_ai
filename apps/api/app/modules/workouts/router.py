"""Live workout tracking and offline sync (ADR 0003). Implemented in M3; /today in M2."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.common.schemas import Cursor, Limit, Page
from app.deps import CurrentUser, SessionDep, current_user
from app.domain.science_config import ScienceDefaults
from app.errors import ErrorResponse, planned
from app.modules.programs import service as programs
from app.modules.workouts.schemas import (
    CompleteWorkoutRequest,
    SetOpsRequest,
    SetOpsResponse,
    StartWorkoutRequest,
    TodayWorkout,
    WorkoutSession,
    WorkoutSummary,
)
from app.science import get_science_defaults

M = "M3"
router = APIRouter(prefix="/workouts", tags=["workouts"], dependencies=[Depends(current_user)])


@router.get(
    "/today", response_model=TodayWorkout, summary="Today's planned day, rest and play included"
)
async def today(
    local_date: date,
    timezone: str,
    ctx: CurrentUser,
    session: SessionDep,
    cfg: Annotated[ScienceDefaults, Depends(get_science_defaults)],
) -> TodayWorkout:
    day, week, phase, flags, kind = await programs.today(session, ctx.user_id, cfg, local_date)
    return TodayWorkout(
        local_date=local_date,
        kind=kind,
        day=day,
        week_number=week,
        phase_name=phase,
        spacing_flags=flags,
        active_session_id=None,  # sessions arrive in M3
    )


@router.post(
    "/start",
    response_model=WorkoutSession,
    status_code=201,
    summary="Start a session and snapshot the prescription",
    responses={409: {"model": ErrorResponse, "description": "Another session is already active"}},
)
async def start_workout(body: StartWorkoutRequest) -> WorkoutSession:
    planned(M)


@router.get(
    "/active", response_model=WorkoutSession | None, summary="The one active session, if any"
)
async def active_workout() -> WorkoutSession | None:
    planned(M)


@router.post(
    "/sets",
    response_model=SetOpsResponse,
    summary="Apply an ordered batch of idempotent operations from the client outbox",
)
async def apply_set_operations(body: SetOpsRequest) -> SetOpsResponse:
    planned(M)


@router.get("/history", response_model=Page[WorkoutSummary], summary="Past sessions, newest first")
async def history(cursor: Cursor = None, limit: Limit = 30) -> Page[WorkoutSummary]:
    planned(M)


@router.get(
    "/{session_id}", response_model=WorkoutSession, summary="One session as it was performed"
)
async def get_workout(session_id: UUID) -> WorkoutSession:
    planned(M)


@router.post("/{session_id}/complete", response_model=WorkoutSession, summary="Finish a session")
async def complete_workout(session_id: UUID, body: CompleteWorkoutRequest) -> WorkoutSession:
    planned(M)
