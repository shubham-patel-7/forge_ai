from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.common.schemas import ApiModel, IntensityTag, LabelledValue, RailNotice, Source

GoalType = Literal[
    "fat_loss", "maintenance", "muscle_gain", "recomposition", "athletic_performance"
]


class MacroTargets(ApiModel):
    calories_kcal: float
    protein_g: float
    fat_g: float
    carbs_g: float
    fibre_g: float | None = None


class DayTypeTarget(MacroTargets):
    day_type: IntensityTag


class CalculateRequest(ApiModel):
    """Stateless calculator. Uses the stored profile unless a field is overridden here."""

    weight_kg: float | None = Field(default=None, gt=25, lt=400)
    goal_type: GoalType
    deficit_input_kind: Literal["rate_pct", "kcal_per_day"] | None = None
    deficit_input_value: float | None = Field(default=None, ge=0)
    surplus_pct: float | None = Field(default=None, ge=0)


class CalculateResponse(ApiModel):
    status: Literal["ok", "withheld"] = Field(
        description="`withheld` when a screening flag means targets are not auto-set"
    )
    withheld_reason: str | None = None
    bmr_kcal: LabelledValue | None
    tdee_kcal: LabelledValue | None
    targets: MacroTargets | None
    protein_basis: Literal["body_weight", "lean_mass", "goal_weight"] | None
    effective_rate_pct_per_week: float | None
    rail_notices: list[RailNotice]
    disclaimer: str


class GoalRequest(ApiModel):
    goal_type: GoalType
    deficit_input_kind: Literal["rate_pct", "kcal_per_day"] | None = None
    deficit_input_value: float | None = Field(default=None, ge=0)
    goal_weight_kg: float | None = Field(default=None, gt=25, lt=400)
    starts_on: date
    day_type_targets: bool | None = None


class Goal(ApiModel):
    id: UUID
    goal_type: GoalType
    status: Literal["active", "ended"]
    effective_rate_pct_per_week: float | None
    clamped_by_rail: bool
    rail_notices: list[RailNotice]
    goal_weight_kg: float | None
    starts_on: date
    targets: MacroTargets
    day_type_targets: list[DayTypeTarget]


class MacrosToday(ApiModel):
    local_date: date
    day_type: IntensityTag | None
    targets: MacroTargets
    source: Source
    formula_name: str
    formula_version: str


class WeightLogInput(ApiModel):
    id: UUID | None = Field(default=None, description="Optional client-generated ID")
    local_date: date
    timezone: str
    weight_kg: float = Field(gt=25, lt=400)
    source: Literal["measured", "user_entered"] = "user_entered"
    day_flag: Literal["none", "travel", "illness"] = "none"


class WeightLog(WeightLogInput):
    trend_weight_kg: float | None = Field(
        description="Smoothed trend. Interpret this, never a single weigh-in."
    )


class Maintenance(ApiModel):
    id: UUID | None
    status: Literal["insufficient_data", "proposed", "approved", "ignored", "auto_applied"]
    insufficient_reason: str | None
    observed_tdee_kcal: LabelledValue | None
    formula_tdee_kcal: LabelledValue | None
    blended_tdee_kcal: LabelledValue | None
    proposed_change_pct: float | None
    window_start: date | None
    window_end: date | None
    complete_day_share: float | None
    weigh_ins_per_week: float | None
    wording: str = Field(description='Always framed as "based on what you logged"')
    engine_version: str


class MaintenanceDecision(ApiModel):
    decision: Literal["approve", "ignore"]


class FoodLogInput(ApiModel):
    id: UUID = Field(description="Client-generated")
    client_op_id: UUID
    local_date: date
    timezone: str
    meal_slot: Literal["breakfast", "lunch", "dinner", "snack", "pre_workout", "post_workout"]
    food_item_id: UUID | None = None
    recipe_id: UUID | None = None
    serving_id: UUID | None = None
    serving_count: float | None = Field(default=None, gt=0)
    quantity_g: float = Field(gt=0)
    entry_method: Literal["search", "barcode", "photo_confirmed", "saved_meal", "plan"] = "search"


class FoodLogUpdate(ApiModel):
    client_op_id: UUID
    meal_slot: str | None = None
    serving_id: UUID | None = None
    serving_count: float | None = Field(default=None, gt=0)
    quantity_g: float | None = Field(default=None, gt=0)


class FoodLog(ApiModel):
    id: UUID
    local_date: date
    meal_slot: str
    name: str
    quantity_g: float
    serving_label: str | None
    serving_count: float | None
    nutrients: MacroTargets = Field(
        description="Snapshot taken at log time, from the food database"
    )
    logged_at: datetime


class DayLog(ApiModel):
    local_date: date
    complete_logged_day: bool
    entries: list[FoodLog]
    totals: MacroTargets
    targets: MacroTargets | None


class DayStatusInput(ApiModel):
    timezone: str
    complete_logged_day: bool
    cycle_phase: str | None = None


class NutritionSummary(ApiModel):
    from_date: date
    to_date: date
    average_intake: MacroTargets | None
    complete_days: int
    logged_days: int
    adherence_pct: float | None = Field(description="Shown as adherence, never pass/fail")


class HabitTarget(ApiModel):
    habit: Literal["steps", "sleep_hours"]
    target_min: float
    target_max: float


class HabitLogInput(ApiModel):
    local_date: date
    habit: Literal["steps", "sleep_hours"]
    value: float = Field(ge=0)
    source: Literal["user_entered", "measured"] = "user_entered"


class DietPlanRequest(ApiModel):
    week_start: date
    meals_per_day: int = Field(default=3, ge=2, le=6)
    max_cooking_minutes: int | None = None
    budget_level: Literal["low", "medium", "high"] | None = None
    region: str | None = None


class DietPlanItem(ApiModel):
    food_item_id: UUID
    name: str
    quantity_g: float
    household_measure: str | None = Field(description="e.g. 2 rotis, 1 katori")
    nutrients: MacroTargets


class DietPlanMeal(ApiModel):
    day_index: int
    meal_slot: str
    items: list[DietPlanItem]
    totals: MacroTargets


class DietPlan(ApiModel):
    id: UUID
    week_start: date
    status: Literal["proposed", "active", "archived"]
    meals: list[DietPlanMeal]
    daily_totals: list[MacroTargets]
    within_tolerance: bool
    generator_version: str


class ShoppingItem(ApiModel):
    food_item_id: UUID
    name: str
    total_g: float
    state: Literal["raw", "cooked", "as_sold"]
