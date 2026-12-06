from datetime import date, datetime
from typing import Literal

from pydantic import Field

from app.common.schemas import ApiModel, ExperienceLevel, LabelledValue, SafetyNotice

ActivityLevel = Literal["sedentary", "light", "moderate", "high", "very_high"]
Goal = Literal[
    "fat_loss", "maintenance", "muscle_gain", "recomposition", "athletic_performance", "mobility"
]
LimitationTag = Literal[
    "shoulder",
    "knee",
    "low_back",
    "wrist",
    "elbow",
    "ankle",
    "achilles",
    "hamstring",
    "high_impact",
]
ScreeningKind = Literal["parq", "scoff", "special_situation"]
ScreeningOutcome = Literal[
    "clear",
    "parq_positive",
    "ed_positive",
    "pregnancy_postpartum",
    "diabetes_medicated",
    "kidney_disease",
    "cardiac_or_hypertension",
    "recent_surgery_injury",
]
MeasurementMetric = Literal["waist_cm", "neck_cm", "hip_cm", "body_fat_pct"]


class Profile(ApiModel):
    date_of_birth: date
    sex_for_equations: Literal["male", "female", "average"] = Field(
        description="Selects the Mifflin-St Jeor constant only (ADR 0005)"
    )
    height_cm: float = Field(ge=100, le=250)
    experience_level: ExperienceLevel
    training_age_months: int = Field(ge=0)
    activity_level: ActivityLevel
    primary_goal: Goal
    diet_type: Literal["vegetarian", "eggetarian", "non_vegetarian", "vegan"] | None = None
    training_days_per_week: int | None = Field(default=None, ge=2, le=6)
    session_duration_min: int | None = Field(default=None, ge=15, le=180)
    region: str | None = None
    timezone: str


class ScreeningSubmission(ApiModel):
    """Answers are evaluated and discarded. Only the outcome is stored (science spec §2.1)."""

    kind: ScreeningKind
    questionnaire_version: str
    answers: list[bool]
    acknowledged: bool = False


class ScreeningResult(ApiModel):
    kind: ScreeningKind
    outcome: ScreeningOutcome
    acknowledged: bool
    clearance_confirmed: bool
    restrictions: list[str] = Field(description="Feature restrictions now in force")
    message: str
    completed_at: datetime


class ClearanceConfirmation(ApiModel):
    """The user states that a doctor has cleared them to train (science spec §2.1)."""

    confirmed: Literal[True]


class Measurement(ApiModel):
    local_date: date
    timezone: str
    metric: MeasurementMetric
    value: float = Field(gt=0)
    source: Literal["measured", "user_entered", "estimated"]


class Limitations(ApiModel):
    active: list[LimitationTag]


class Assessment(ApiModel):
    """Every value carries its source and formula version. Missing inputs give null, not a guess."""

    bmi: LabelledValue | None
    bmi_category: str | None
    whtr: LabelledValue | None
    whtr_band: Literal["below_threshold", "at_or_above_threshold"] | None
    body_fat_pct: LabelledValue | None
    fat_mass_kg: LabelledValue | None
    lean_mass_kg: LabelledValue | None
    bmr_kcal: LabelledValue | None
    tdee_kcal: LabelledValue | None
    missing_inputs: list[str] = Field(description='"<input>: <what it is needed for>"')
    safety_notices: list[SafetyNotice]
    disclaimer: str
