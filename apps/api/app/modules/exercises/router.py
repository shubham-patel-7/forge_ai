"""Exercise library and smart alternatives."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.common.schemas import Cursor, Limit, LoggingModality, Page
from app.deps import CurrentUser, SessionDep, current_user
from app.modules.exercises import alternatives as alternatives_service
from app.modules.exercises import service
from app.modules.exercises.schemas import (
    AlternativesRequest,
    AlternativesResponse,
    Exercise,
    ExerciseCreate,
    ExerciseSummary,
    ExerciseUpdate,
    FavouriteInput,
)

router = APIRouter(prefix="/exercises", tags=["exercises"], dependencies=[Depends(current_user)])


@router.get("", response_model=Page[ExerciseSummary], summary="Search and filter exercises")
async def search_exercises(
    ctx: CurrentUser,
    session: SessionDep,
    q: str | None = Query(default=None, max_length=80),
    muscle: str | None = None,
    pattern: str | None = None,
    equipment: str | None = None,
    modality: LoggingModality | None = None,
    available_only: bool = Query(default=False, description="Only what my equipment supports"),
    favourites_only: bool = False,
    cursor: Cursor = None,
    limit: Limit = 30,
) -> Page[ExerciseSummary]:
    items, next_cursor = await service.search(
        session,
        ctx.user_id,
        q=q,
        muscle=muscle,
        pattern=pattern,
        equipment=equipment,
        modality=modality,
        available_only=available_only,
        favourites_only=favourites_only,
        cursor=cursor,
        limit=limit,
    )
    return Page[ExerciseSummary](items=items, next_cursor=next_cursor)


@router.post("", response_model=Exercise, status_code=201, summary="Create a custom exercise")
async def create_exercise(body: ExerciseCreate, ctx: CurrentUser, session: SessionDep) -> Exercise:
    return await service.create(session, ctx.user_id, body)


@router.post(
    "/alternatives",
    response_model=AlternativesResponse,
    summary="3-5 alternatives with fidelity labels, or an honest 'no comparable option'",
)
async def alternatives(
    body: AlternativesRequest, ctx: CurrentUser, session: SessionDep
) -> AlternativesResponse:
    return await alternatives_service.alternatives(session, ctx.user_id, body)


@router.get("/{exercise_id}", response_model=Exercise, summary="Exercise detail")
async def get_exercise(exercise_id: UUID, ctx: CurrentUser, session: SessionDep) -> Exercise:
    return await service.detail(session, ctx.user_id, exercise_id)


@router.patch("/{exercise_id}", response_model=Exercise, summary="Edit a custom exercise")
async def update_exercise(
    exercise_id: UUID, body: ExerciseUpdate, ctx: CurrentUser, session: SessionDep
) -> Exercise:
    return await service.update(session, ctx.user_id, exercise_id, body)


@router.delete("/{exercise_id}", status_code=204, summary="Soft-delete a custom exercise")
async def delete_exercise(exercise_id: UUID, ctx: CurrentUser, session: SessionDep) -> None:
    await service.soft_delete(session, ctx.user_id, exercise_id)


@router.put("/{exercise_id}/favourite", status_code=204, summary="Mark favourite or dislike")
async def set_favourite(
    exercise_id: UUID, body: FavouriteInput, ctx: CurrentUser, session: SessionDep
) -> None:
    await service.set_favourite(session, ctx.user_id, exercise_id, body.sentiment)


@router.delete("/{exercise_id}/favourite", status_code=204, summary="Clear favourite or dislike")
async def clear_favourite(exercise_id: UUID, ctx: CurrentUser, session: SessionDep) -> None:
    await service.clear_favourite(session, ctx.user_id, exercise_id)
