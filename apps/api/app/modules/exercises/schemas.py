from typing import Literal
from uuid import UUID

from pydantic import Field

from app.common.schemas import ApiModel, Fidelity, LoggingModality


class MuscleActivation(ApiModel):
    muscle: str
    activation: float = Field(gt=0, le=1, description="Primary 1.0, secondary 0.3-0.6")
    role: Literal["primary", "secondary"]


class ExerciseSummary(ApiModel):
    id: UUID
    name: str
    logging_modality: LoggingModality
    primary_pattern: str
    primary_muscles: list[str]
    equipment: list[str]
    beginner_suitable: bool
    is_custom: bool
    is_favourite: bool
    rir_floor: float = Field(
        default=0,
        description="Fewest reps in reserve allowed: 1 for heavy barbell squat, bench and deadlift",
    )
    review_status: Literal["draft", "reviewed", "custom"] = Field(
        description="`draft` content is unreviewed and is only served in local and test"
    )


class Exercise(ExerciseSummary):
    canonical_id: UUID | None
    laterality: Literal["bilateral", "unilateral"]
    loading_type: str
    impact_level: Literal["low", "high"]
    stability_demand: int = Field(ge=1, le=5)
    skill_demand: int = Field(ge=1, le=5)
    muscles: list[MuscleActivation]
    patterns: list[str]
    joint_stress_tags: list[str]
    contraindication_tags: list[str]
    objective_tags: list[str]
    default_rep_range: tuple[int, int] | None
    cues: list[str] = Field(max_length=3)
    common_mistakes: list[str]
    setup: str | None
    bracing: str | None
    regressions: list[UUID]
    progressions: list[UUID]
    media: list[str]
    data_source: str | None
    attribution: str | None


class ExerciseCreate(ApiModel):
    id: UUID | None = Field(default=None, description="Optional client-generated ID")
    name: str = Field(min_length=2, max_length=120)
    canonical_id: UUID | None = Field(
        default=None, description="Master exercise this is a variation of (prevents duplicates)"
    )
    logging_modality: LoggingModality
    primary_pattern: str
    muscles: list[MuscleActivation] = Field(min_length=1)
    equipment: list[str] = []
    laterality: Literal["bilateral", "unilateral"] = "bilateral"
    notes: str | None = Field(default=None, max_length=1000)


class ExerciseUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    muscles: list[MuscleActivation] | None = None
    equipment: list[str] | None = None
    notes: str | None = Field(default=None, max_length=1000)


class FavouriteInput(ApiModel):
    sentiment: Literal["favourite", "dislike"] = "favourite"


class AlternativesRequest(ApiModel):
    exercise_id: UUID
    workout_session_id: UUID | None = None
    unavailable_equipment: list[str] = Field(default=[], description="Not accessible today")
    limit: int = Field(default=5, ge=3, le=5)


class ScoreComponent(ApiModel):
    component: Literal[
        "muscle_similarity",
        "pattern_similarity",
        "objective",
        "resistance_adequacy",
        "difficulty",
        "preference",
    ]
    score: float = Field(ge=0, le=1)
    weight: float


class Alternative(ApiModel):
    exercise: ExerciseSummary
    fidelity: Fidelity
    score: float = Field(
        ge=0, lt=1, description="Never 1.0: a different exercise is never identical"
    )
    differences: list[str]
    explanation: str = Field(description="Template-generated from the score components")
    components: list[ScoreComponent]
    expert_reviewed: bool


class AlternativesResponse(ApiModel):
    status: Literal["ok", "no_comparable_option"]
    alternatives: list[Alternative]
    closest_regression: ExerciseSummary | None = None
    closest_progression: ExerciseSummary | None = None
    excluded_count: int
    engine_version: str
