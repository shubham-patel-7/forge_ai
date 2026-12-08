from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from app.common.schemas import ApiModel, IntensityTag, LoggingModality, SetStatus, SetType
from app.modules.exercises.schemas import ExerciseSummary
from app.modules.programs.schemas import Prescription, ProgramDay

# --- per-modality metrics (validated JSONB on set_logs) ---------------------------------------


class DistanceTimeMetrics(ApiModel):
    modality: Literal["distance_time"]
    time_s: float | None = Field(default=None, gt=0)
    effort_pct: float | None = Field(default=None, gt=0, le=100)


class JumpMetrics(ApiModel):
    modality: Literal["jump"]
    contacts: int = Field(ge=1)
    height_cm: float | None = Field(default=None, gt=0)
    box_height_cm: float | None = Field(default=None, gt=0)


class ThrowMetrics(ApiModel):
    modality: Literal["throw"]
    implement_kg: float | None = Field(default=None, gt=0)
    throw_distance_m: float | None = Field(default=None, gt=0)


class CardioZoneMetrics(ApiModel):
    modality: Literal["cardio_zone"]
    zone: int | None = Field(default=None, ge=1, le=5)
    avg_hr: int | None = Field(default=None, ge=30, le=240)


class AssistedMetrics(ApiModel):
    modality: Literal["assisted_reps"]
    assist_kg: float = Field(ge=0)


class FreeActivityMetrics(ApiModel):
    modality: Literal["free_activity"]
    activity: str | None = None
    session_rpe: float = Field(ge=1, le=10)


SetMetrics = Annotated[
    DistanceTimeMetrics
    | JumpMetrics
    | ThrowMetrics
    | CardioZoneMetrics
    | AssistedMetrics
    | FreeActivityMetrics,
    Field(discriminator="modality"),
]


class SetLog(ApiModel):
    id: UUID = Field(description="Client-generated")
    exercise_session_id: UUID
    set_index: int = Field(ge=0)
    set_type: SetType = Field(description="Warm-ups never count toward volume, PRs or progression")
    status: SetStatus
    reps: int | None = Field(default=None, ge=0)
    load_kg: float | None = Field(default=None, ge=0)
    duration_s: int | None = Field(default=None, ge=0)
    distance_m: float | None = Field(default=None, ge=0)
    rir: float | None = Field(default=None, ge=0, le=10)
    rpe: float | None = Field(default=None, ge=1, le=10)
    metrics: SetMetrics | None = None
    pain_flag: bool = False
    notes: str | None = Field(default=None, max_length=500)
    client_updated_at: AwareDatetime


class ExerciseSession(ApiModel):
    id: UUID
    position: int
    planned_exercise: ExerciseSummary
    performed_exercise: ExerciseSummary = Field(description="Differs from planned after a swap")
    substitution_reason: str | None
    logging_modality: LoggingModality
    prescription_snapshot: Prescription
    quality_over_fatigue: bool
    pain_flag: bool
    skipped: bool = Field(description="The whole exercise was skipped; its sets stay as they were")
    done: bool = Field(description="Derived: every set completed or skipped. Never stored.")
    sets: list[SetLog]


class WorkoutSession(ApiModel):
    id: UUID
    status: Literal["active", "paused", "completed", "abandoned"]
    program_day_id: UUID | None
    program_version_id: UUID | None
    intensity_tag: IntensityTag | None
    local_date: date
    timezone: str
    started_at: AwareDatetime
    completed_at: AwareDatetime | None
    active_duration_s: int
    progress_pct: float = Field(ge=0, le=100)
    exercises: list[ExerciseSession]


class WorkoutSummary(ApiModel):
    id: UUID
    local_date: date
    status: Literal["active", "paused", "completed", "abandoned"]
    title: str | None
    intensity_tag: IntensityTag | None
    active_duration_s: int
    working_sets: int
    volume_kg: float | None


class TodayWorkout(ApiModel):
    local_date: date
    kind: Literal["training", "play", "rest", "no_active_program"]
    day: ProgramDay | None
    week_number: int | None
    phase_name: str | None
    spacing_flags: list[str] = Field(description="e.g. optional/low-intensity after a heavy day")
    active_session_id: UUID | None
    readiness: Literal["good", "moderate", "poor", "unknown"] = Field(
        description="From today's readiness check; unknown until it is answered"
    )


class StartWorkoutRequest(ApiModel):
    id: UUID = Field(description="Client-generated session ID")
    program_day_id: UUID | None = None
    local_date: date
    timezone: str
    started_at: AwareDatetime
    exercise_session_ids: list[UUID] = Field(
        default=[], description="Client-generated IDs, in slot order"
    )


# --- sync operations --------------------------------------------------------------------------


class _Op(ApiModel):
    client_op_id: UUID
    client_updated_at: AwareDatetime


class UpsertSetOp(_Op):
    op: Literal["upsert_set"]
    set: SetLog


class DeleteSetOp(_Op):
    op: Literal["delete_set"]
    set_id: UUID
    exercise_session_id: UUID = Field(
        description="Lets a delete that arrives before its set still block the older edit"
    )


class SwapExerciseOp(_Op):
    op: Literal["swap_exercise"]
    exercise_session_id: UUID
    performed_exercise_id: UUID
    reason: str


class AddExerciseOp(_Op):
    op: Literal["add_exercise"]
    exercise_session_id: UUID
    workout_session_id: UUID
    exercise_id: UUID
    position: int


class ReorderOp(_Op):
    op: Literal["reorder"]
    workout_session_id: UUID
    exercise_session_ids: list[UUID]


class FlagExerciseOp(_Op):
    op: Literal["flag_exercise"]
    exercise_session_id: UUID
    pain_flag: bool | None = None
    skipped: bool | None = None


class SessionStateOp(_Op):
    op: Literal["session_state"]
    workout_session_id: UUID
    status: Literal["active", "paused"]
    active_duration_s: int


SetOperation = Annotated[
    UpsertSetOp
    | DeleteSetOp
    | SwapExerciseOp
    | AddExerciseOp
    | ReorderOp
    | FlagExerciseOp
    | SessionStateOp,
    Field(discriminator="op"),
]


class SetOpsRequest(ApiModel):
    operations: list[SetOperation] = Field(min_length=1, max_length=200)


class OpResult(ApiModel):
    client_op_id: UUID
    result: Literal["applied", "duplicate", "stale_ignored", "rejected"]
    reason: str | None = None


class SetOpsResponse(ApiModel):
    results: list[OpResult]
    server_time: AwareDatetime


class CompleteWorkoutRequest(ApiModel):
    completed_at: AwareDatetime
    active_duration_s: int = Field(ge=0)
    notes: str | None = Field(default=None, max_length=2000)


class LastPerformance(ApiModel):
    """The most recent finished session's working sets for one exercise."""

    exercise_id: UUID
    local_date: date
    sets: list[SetLog]
