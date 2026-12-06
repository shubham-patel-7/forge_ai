from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.common.schemas import ApiModel, ExperienceLevel, IntensityTag, LoggingModality
from app.modules.exercises.schemas import ExerciseSummary

SlotCategory = Literal[
    "speed_power", "strength", "accessory", "conditioning", "mobility", "free_activity"
]


class Prescription(ApiModel):
    """What a slot asks for. Speed/power slots carry no RIR target and no failure work (rule 14)."""

    sets: int | None = Field(default=None, ge=1)
    rep_min: int | None = Field(default=None, ge=1)
    rep_max: int | None = Field(default=None, ge=1)
    rir_target: float | None = Field(default=None, ge=0, le=5)
    rest_s: int | None = Field(default=None, ge=0)
    distance_m: float | None = Field(default=None, gt=0)
    duration_s: int | None = Field(default=None, gt=0)
    effort_pct: float | None = Field(default=None, gt=0, le=100)
    contacts: int | None = Field(default=None, ge=1)
    zone: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = None


class Slot(ApiModel):
    id: UUID
    position: int
    intent: str
    category: SlotCategory
    allowed_patterns: list[str]
    logging_modality: LoggingModality
    quality_over_fatigue: bool
    prescription: Prescription
    resolved_exercise: ExerciseSummary | None
    is_fallback: bool = False
    resolution_reason: str | None = None


class ProgramDay(ApiModel):
    id: UUID
    day_index: int = Field(ge=0, le=6)
    title: str
    intensity_tag: IntensityTag
    optional: bool
    estimated_duration_min: int | None
    slots: list[Slot]


class ProgramWeek(ApiModel):
    id: UUID
    week_number: int
    phase_name: str
    volume_multiplier: float
    intensity_band: str | None
    focus: str | None
    is_planned_deload: bool
    notes: str | None
    days: list[ProgramDay]


class ProgramVersion(ApiModel):
    id: UUID
    version_number: int
    created_by: Literal["user", "planner", "coach_proposal"]
    created_at: datetime
    weeks: list[ProgramWeek]


class ProgramSummary(ApiModel):
    id: UUID
    name: str
    category: str
    status: Literal["draft", "active", "archived"]
    duration_weeks: int
    days_per_week: int
    current_version_number: int
    is_library: bool


class Program(ProgramSummary):
    current_version: ProgramVersion
    attribution: str | None


class SlotInput(ApiModel):
    intent: str
    category: SlotCategory
    allowed_patterns: list[str] = []
    logging_modality: LoggingModality
    prescription: Prescription
    exercise_id: UUID | None = Field(default=None, description="Pin a specific exercise")


class DayInput(ApiModel):
    day_index: int = Field(ge=0, le=6)
    title: str
    intensity_tag: IntensityTag
    optional: bool = False
    slots: list[SlotInput] = []


class WeekInput(ApiModel):
    week_number: int = Field(ge=1)
    phase_name: str
    volume_multiplier: float = Field(default=1.0, ge=0.3, le=1.5)
    is_planned_deload: bool = False
    intensity_band: str | None = None
    focus: str | None = None
    notes: str | None = None
    days: list[DayInput]


class ProgramWrite(ApiModel):
    """Create a programme, or (PATCH) create a new immutable version of one."""

    name: str = Field(min_length=2, max_length=120)
    category: str
    weeks: list[WeekInput] = Field(min_length=1)


class GenerateRequest(ApiModel):
    goal: str
    experience_level: ExperienceLevel
    days_per_week: int = Field(ge=2, le=6)
    session_duration_min: int = Field(ge=15, le=180)
    category: str | None = None
    duration_weeks: int = Field(default=4, ge=1, le=16)


class GenerateResponse(ApiModel):
    program: Program
    planner_version: str
    adjustments: list[str] = Field(
        description="What the planner changed and why, e.g. capped days for a beginner"
    )
