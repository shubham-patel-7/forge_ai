"""Calories, macros, weight and maintenance (M6); food logging and diet plans (M7)."""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends

from app.common.schemas import Cursor, Limit, Page
from app.db.models import WeightLog as WeightLogRow
from app.deps import CurrentUser, SessionDep, current_user
from app.errors import planned
from app.modules.nutrition import service
from app.modules.nutrition.schemas import (
    CalculateRequest,
    CalculateResponse,
    DayLog,
    DayStatusInput,
    DietPlan,
    DietPlanRequest,
    FoodLog,
    FoodLogInput,
    FoodLogUpdate,
    Goal,
    GoalRequest,
    HabitLogInput,
    HabitTarget,
    MacrosToday,
    Maintenance,
    MaintenanceDecision,
    NutritionSummary,
    ShoppingItem,
    WeightLog,
    WeightLogInput,
)

router = APIRouter(prefix="/nutrition", tags=["nutrition"], dependencies=[Depends(current_user)])


@router.post("/calculate", response_model=CalculateResponse, summary="Calorie and macro calculator")
async def calculate(body: CalculateRequest) -> CalculateResponse:
    planned("M6")


@router.post("/goals", response_model=Goal, status_code=201, summary="Set a goal (rails enforced)")
async def set_goal(body: GoalRequest) -> Goal:
    planned("M6")


@router.get("/goals/current", response_model=Goal | None, summary="Active goal and targets")
async def current_goal() -> Goal | None:
    planned("M6")


@router.get("/macros", response_model=MacrosToday, summary="Targets for a day, by day type")
async def macros(local_date: date) -> MacrosToday:
    planned("M6")


@router.get("/maintenance", response_model=Maintenance, summary="Adaptive maintenance estimate")
async def maintenance() -> Maintenance:
    planned("M6")


@router.post(
    "/maintenance/{estimate_id}/decision",
    response_model=Maintenance,
    summary="Approve or ignore a proposed adjustment",
)
async def decide_maintenance(estimate_id: UUID, body: MaintenanceDecision) -> Maintenance:
    planned("M6")


def _weight(row: WeightLogRow) -> WeightLog:
    return WeightLog(
        id=row.id,
        local_date=row.local_date,
        timezone=row.timezone,
        weight_kg=float(row.weight_kg),
        source=row.source,
        day_flag=row.day_flag,
        trend_weight_kg=float(row.trend_weight_kg) if row.trend_weight_kg is not None else None,
    )


@router.post("/weight-log", response_model=WeightLog, status_code=201, summary="Upsert a weigh-in")
async def log_weight(body: WeightLogInput, ctx: CurrentUser, session: SessionDep) -> WeightLog:
    return _weight(await service.upsert_weight(session, ctx.user_id, body))


@router.get("/weight-log", response_model=Page[WeightLog], summary="Weigh-ins with trend weight")
async def list_weight(
    ctx: CurrentUser,
    session: SessionDep,
    from_date: date | None = None,
    to_date: date | None = None,
    cursor: Cursor = None,
    limit: Limit = 90,
) -> Page[WeightLog]:
    rows, next_cursor = await service.list_weights(
        session, ctx.user_id, from_date=from_date, to_date=to_date, cursor=cursor, limit=limit
    )
    return Page[WeightLog](items=[_weight(r) for r in rows], next_cursor=next_cursor)


@router.delete("/weight-log/{local_date}", status_code=204, summary="Remove a weigh-in")
async def delete_weight(local_date: date, ctx: CurrentUser, session: SessionDep) -> None:
    await service.delete_weight(session, ctx.user_id, local_date)


@router.get("/habits", response_model=list[HabitTarget], summary="Step and sleep targets")
async def habits() -> list[HabitTarget]:
    planned("M6")


@router.put("/habits/log", status_code=204, summary="Log steps or sleep for a day")
async def log_habit(body: HabitLogInput) -> None:
    planned("M6")


@router.get("/food-log", response_model=DayLog, summary="A day's food log with totals")
async def get_food_log(local_date: date) -> DayLog:
    planned("M7")


@router.post(
    "/food-log", response_model=FoodLog, status_code=201, summary="Log a food (idempotent)"
)
async def create_food_log(body: FoodLogInput) -> FoodLog:
    planned("M7")


@router.patch("/food-log/{entry_id}", response_model=FoodLog, summary="Edit a log entry")
async def update_food_log(entry_id: UUID, body: FoodLogUpdate) -> FoodLog:
    planned("M7")


@router.delete("/food-log/{entry_id}", status_code=204, summary="Delete a log entry")
async def delete_food_log(entry_id: UUID) -> None:
    planned("M7")


@router.put("/days/{local_date}", status_code=204, summary="Mark a day as completely logged")
async def set_day_status(local_date: date, body: DayStatusInput) -> None:
    planned("M7")


@router.get(
    "/summary", response_model=NutritionSummary, summary="Intake and adherence over a range"
)
async def summary(from_date: date, to_date: date) -> NutritionSummary:
    planned("M7")


@router.post(
    "/diet-plans/generate",
    response_model=DietPlan,
    status_code=201,
    summary="Generate a weekly plan",
)
async def generate_diet_plan(body: DietPlanRequest) -> DietPlan:
    planned("M7")


@router.get("/diet-plans/current", response_model=DietPlan | None, summary="Active meal plan")
async def current_diet_plan() -> DietPlan | None:
    planned("M7")


@router.post("/diet-plans/{plan_id}/activate", response_model=DietPlan, summary="Accept a plan")
async def activate_diet_plan(plan_id: UUID) -> DietPlan:
    planned("M7")


@router.get(
    "/diet-plans/{plan_id}/shopping-list",
    response_model=list[ShoppingItem],
    summary="Derived shopping list",
)
async def shopping_list(plan_id: UUID) -> list[ShoppingItem]:
    planned("M7")
