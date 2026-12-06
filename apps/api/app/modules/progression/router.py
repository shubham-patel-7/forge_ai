"""Progressive overload recommendations and analytics. Implemented in M5."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import Field

from app.common.schemas import ApiModel, Cursor, LabelledValue, Limit, Page
from app.deps import current_user
from app.errors import planned

M = "M5"
router = APIRouter(tags=["progression"], dependencies=[Depends(current_user)])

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


class Recommendation(ApiModel):
    id: UUID
    exercise_id: UUID
    action: Action
    new_load_kg: float | None
    new_reps: int | None
    reason_code: str
    reason: str = Field(description="Generated from reason_code + evidence, never free LLM text")
    evidence: list[dict[str, Any]]
    confidence: Literal["low", "medium", "high"]
    method: Literal["double_progression", "linear", "rir_based", "modality_specific"]
    engine_version: str
    created_at: datetime


class PersonalRecord(ApiModel):
    exercise_id: UUID
    record_type: Literal["e1rm", "load", "reps_at_load", "time_at_distance", "jump_height"]
    value: LabelledValue
    confidence: Literal["low", "medium", "high"]
    achieved_on: date
    set_log_id: UUID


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


@router.get(
    "/progression/recommendations",
    response_model=list[Recommendation],
    summary="Next-session recommendation per exercise, with reason and evidence",
)
async def recommendations(
    exercise_id: UUID | None = None, workout_session_id: UUID | None = None
) -> list[Recommendation]:
    planned(M)


@router.get(
    "/progression/history", response_model=Page[Recommendation], summary="Past recommendations"
)
async def progression_history(
    exercise_id: UUID | None = None, cursor: Cursor = None, limit: Limit = 30
) -> Page[Recommendation]:
    planned(M)


@router.get("/progression/records", response_model=list[PersonalRecord], summary="Personal records")
async def records(exercise_id: UUID | None = None) -> list[PersonalRecord]:
    planned(M)


@router.get("/analytics/strength", response_model=StrengthSeries, summary="Strength trend")
async def strength(exercise_id: UUID, weeks: int = 12) -> StrengthSeries:
    planned(M)


@router.get(
    "/analytics/volume", response_model=list[VolumeSeries], summary="Weekly volume per muscle"
)
async def volume(weeks: int = 12) -> list[VolumeSeries]:
    planned(M)


@router.get("/analytics/consistency", response_model=Consistency, summary="Training consistency")
async def consistency(weeks: int = 12) -> Consistency:
    planned(M)
