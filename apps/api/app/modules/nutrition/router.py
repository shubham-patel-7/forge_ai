"""Calories, macros, weight and maintenance (M6); food logging and diet plans (M7)."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.common.schemas import Cursor, Limit, Page
from app.db.models import WeightLog as WeightLogRow
from app.deps import CurrentUser, SessionDep, current_user
from app.domain import macros as mc
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError
from app.modules.nutrition import logs, plans, service, targets
from app.modules.nutrition.schemas import (
    CalculateRequest,
    CalculateResponse,
    DayLog,
    DayStatusInput,
    DietPlan,
    DietPlanItemUpdate,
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
    SwapOption,
    WeightLog,
    WeightLogInput,
)
from app.science import get_science_defaults

router = APIRouter(prefix="/nutrition", tags=["nutrition"], dependencies=[Depends(current_user)])
ScienceDep = Annotated[ScienceDefaults, Depends(get_science_defaults)]


@router.post("/calculate", response_model=CalculateResponse, summary="Calorie and macro calculator")
async def calculate(
    body: CalculateRequest, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> CalculateResponse:
    return await targets.calculate(session, ctx.user_id, body, cfg)


@router.post("/goals", response_model=Goal, status_code=201, summary="Set a goal (rails enforced)")
async def set_goal(
    body: GoalRequest, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> Goal:
    return await targets.set_goal(session, ctx.user_id, body, cfg)


@router.get("/goals/current", response_model=Goal | None, summary="Active goal and targets")
async def current_goal(ctx: CurrentUser, session: SessionDep) -> Goal | None:
    return await targets.current_goal(session, ctx.user_id)


@router.get("/macros", response_model=MacrosToday, summary="Targets for a day, by day type")
async def macros(local_date: date, ctx: CurrentUser, session: SessionDep) -> MacrosToday:
    found = await targets.macros_for_day(session, ctx.user_id, local_date)
    if found is None:
        raise ApiError(404, "no_active_goal", "Set a nutrition goal to get daily targets.")
    m, day_type = found
    return MacrosToday(
        local_date=local_date,
        day_type=day_type,
        targets=m,
        source="calculated",
        formula_name=mc.FORMULA[0],
        formula_version=mc.FORMULA[1],
    )


@router.get(
    "/maintenance",
    response_model=Maintenance,
    summary="Adaptive maintenance estimate",
    description="Re-checked daily while waiting for data, weekly otherwise. A change is only "
    "proposed: it applies when you approve it, or automatically if you turned auto-adjust on.",
)
async def maintenance(ctx: CurrentUser, session: SessionDep, cfg: ScienceDep) -> Maintenance:
    return await targets.latest_maintenance(session, ctx.user_id, cfg)


@router.post(
    "/maintenance/{estimate_id}/decision",
    response_model=Maintenance,
    summary="Approve or ignore a proposed adjustment",
)
async def decide_maintenance(
    estimate_id: UUID,
    body: MaintenanceDecision,
    ctx: CurrentUser,
    session: SessionDep,
    cfg: ScienceDep,
) -> Maintenance:
    return await targets.decide(session, ctx.user_id, estimate_id, body.decision, cfg)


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
async def log_weight(
    body: WeightLogInput, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> WeightLog:
    return _weight(await service.upsert_weight(session, ctx.user_id, body, cfg))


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
async def delete_weight(
    local_date: date, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> None:
    await service.delete_weight(session, ctx.user_id, local_date, cfg)


@router.get("/habits", response_model=list[HabitTarget], summary="Step and sleep targets")
async def habits(ctx: CurrentUser, session: SessionDep) -> list[HabitTarget]:
    return await targets.habits(session, ctx.user_id)


@router.put("/habits/log", status_code=204, summary="Log steps or sleep for a day")
async def log_habit(body: HabitLogInput, ctx: CurrentUser, session: SessionDep) -> None:
    await targets.log_habit(session, ctx.user_id, body)


@router.get("/food-log", response_model=DayLog, summary="A day's food log with totals")
async def get_food_log(local_date: date, ctx: CurrentUser, session: SessionDep) -> DayLog:
    return await logs.day(session, ctx.user_id, local_date)


@router.post(
    "/food-log",
    response_model=FoodLog,
    status_code=201,
    summary="Log a food (idempotent)",
    description="201 when stored, 200 when the same `client_op_id` or id was already stored.",
)
async def create_food_log(
    body: FoodLogInput, response: Response, ctx: CurrentUser, session: SessionDep
) -> FoodLog:
    entry, created = await logs.create(session, ctx.user_id, body)
    if not created:
        response.status_code = 200
    return entry


@router.patch("/food-log/{entry_id}", response_model=FoodLog, summary="Edit a log entry")
async def update_food_log(
    entry_id: UUID, body: FoodLogUpdate, ctx: CurrentUser, session: SessionDep
) -> FoodLog:
    return await logs.update(session, ctx.user_id, entry_id, body)


@router.delete("/food-log/{entry_id}", status_code=204, summary="Delete a log entry")
async def delete_food_log(entry_id: UUID, ctx: CurrentUser, session: SessionDep) -> None:
    await logs.delete(session, ctx.user_id, entry_id)


@router.put("/days/{local_date}", status_code=204, summary="Mark a day as completely logged")
async def set_day_status(
    local_date: date, body: DayStatusInput, ctx: CurrentUser, session: SessionDep
) -> None:
    await logs.set_day_status(session, ctx.user_id, local_date, body)


@router.get(
    "/summary", response_model=NutritionSummary, summary="Intake and adherence over a range"
)
async def summary(
    from_date: date, to_date: date, ctx: CurrentUser, session: SessionDep
) -> NutritionSummary:
    return await logs.summary(session, ctx.user_id, from_date, to_date)


@router.post(
    "/diet-plans/generate",
    response_model=DietPlan,
    status_code=201,
    summary="Generate a weekly plan",
    description="Diet type, allergens and restrictions are hard filters. The plan is a "
    "proposal until you activate it.",
)
async def generate_diet_plan(
    body: DietPlanRequest, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> DietPlan:
    return await plans.generate(session, ctx.user_id, body, cfg)


@router.get(
    "/diet-plans/current",
    response_model=DietPlan | None,
    summary="Active meal plan, else the newest proposal",
)
async def current_diet_plan(
    ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> DietPlan | None:
    return await plans.current(session, ctx.user_id, cfg)


@router.get("/diet-plans/{plan_id}", response_model=DietPlan, summary="A meal plan")
async def get_diet_plan(
    plan_id: UUID, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> DietPlan:
    return await plans.plan_out(session, await plans.owned_plan(session, ctx.user_id, plan_id), cfg)


@router.post("/diet-plans/{plan_id}/activate", response_model=DietPlan, summary="Accept a plan")
async def activate_diet_plan(
    plan_id: UUID, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> DietPlan:
    return await plans.activate(session, ctx.user_id, plan_id, cfg)


@router.get(
    "/diet-plans/{plan_id}/shopping-list",
    response_model=list[ShoppingItem],
    summary="Derived shopping list",
)
async def shopping_list(plan_id: UUID, ctx: CurrentUser, session: SessionDep) -> list[ShoppingItem]:
    return await plans.shopping_list(session, ctx.user_id, plan_id)


@router.get(
    "/diet-plans/{plan_id}/items/{item_id}/swaps",
    response_model=list[SwapOption],
    summary="Foods that can replace a plan item",
)
async def swap_options(
    plan_id: UUID, item_id: UUID, ctx: CurrentUser, session: SessionDep
) -> list[SwapOption]:
    return await plans.swap_options(session, ctx.user_id, plan_id, item_id)


@router.patch(
    "/diet-plans/{plan_id}/items/{item_id}",
    response_model=DietPlan,
    summary="Swap a food or change a portion",
)
async def update_plan_item(
    plan_id: UUID,
    item_id: UUID,
    body: DietPlanItemUpdate,
    ctx: CurrentUser,
    session: SessionDep,
    cfg: ScienceDep,
) -> DietPlan:
    return await plans.update_item(session, ctx.user_id, plan_id, item_id, body, cfg)
