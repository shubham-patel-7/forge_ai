"""Weekly diet plans: generate, accept, swap, edit portions, shopping list (M7, ADR 0015).

The planner is `domain.diet`. Plans store foods and grams only; every total is computed from
the food records when read, so nothing here can drift from the food database.
"""

from collections import defaultdict
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import seed
from app.db.models import DietPlan, DietPlanItem, DietPlanMeal, FoodItem, FoodServing, UserProfile
from app.domain import diet
from app.domain import nutrients as nu
from app.domain.macros import Macros
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError, not_found
from app.modules.foods.service import macros, per_100g
from app.modules.nutrition import schemas as s
from app.modules.nutrition.targets import week_targets

HALAL_NOTE = "Halal: pork is left out. Whether meat is halal-certified is not checked."
SWAP_OPTIONS = 8


def _portions() -> dict[str, diet.Portion]:
    return {
        k: diet.Portion(v["min"], v["max"], v["step"]) for k, v in seed.foods()["roles"].items()
    }


async def _planner_foods(session: AsyncSession) -> list[diet.Food]:
    rows = list(
        (
            await session.execute(
                select(FoodItem).where(
                    FoodItem.owner_user_id.is_(None),
                    FoodItem.deleted_at.is_(None),
                    FoodItem.diet_class.is_not(None),
                )
            )
        ).scalars()
    )
    defaults = {
        v.food_item_id: v
        for v in (
            await session.execute(select(FoodServing).where(FoodServing.is_default.is_(True)))
        ).scalars()
    }
    out = []
    for r in rows:
        serving = defaults.get(r.id)
        out.append(
            diet.Food(
                id=str(r.id),
                name=r.name,
                state=r.state,
                per_100g=per_100g(r),
                diet=r.diet_class or "",
                allergens=frozenset(r.allergen_tags),
                tags=frozenset(r.restriction_tags),
                roles=tuple(r.planner_roles),
                region=r.region,
                cost=r.cost_level,
                prep_min=r.prep_minutes,
                serving_label=serving.label if serving else None,
                serving_g=float(serving.grams) if serving else None,
                plan_by_serving=r.plan_by_serving,
                raw_id=str(r.raw_counterpart_id) if r.raw_counterpart_id else None,
                yield_factor=float(r.yield_factor) if r.yield_factor is not None else None,
            )
        )
    return out


def _request(body: s.DietPlanRequest, diet_type: str, seed_value: int) -> diet.Request:
    return diet.Request(
        diet_type=diet_type,  # type: ignore[arg-type]
        allergens=frozenset(body.allergens),
        restrictions=frozenset(body.restrictions),
        dislikes=frozenset(str(d) for d in body.dislikes),
        meals_per_day=body.meals_per_day,
        max_cooking_minutes=body.max_cooking_minutes,
        budget=body.budget_level,
        region=body.region,
        seed=seed_value,
    )


def _stored(plan: DietPlan) -> s.DietPlanRequest:
    return s.DietPlanRequest.model_validate(
        {k: v for k, v in plan.constraints.items() if k != "diet_type"}
    )


def _plan_request(plan: DietPlan) -> diet.Request:
    return _request(_stored(plan), plan.constraints["diet_type"], 0)


async def _diet_type(session: AsyncSession, user_id: UUID) -> str:
    found = (
        await session.execute(select(UserProfile.diet_type).where(UserProfile.user_id == user_id))
    ).scalar_one_or_none()
    if found is None:
        raise ApiError(422, "diet_type_missing", "Choose your diet type in your profile first.")
    return found


async def generate(
    session: AsyncSession, user_id: UUID, body: s.DietPlanRequest, cfg: ScienceDefaults
) -> s.DietPlan:
    found = await week_targets(session, user_id, body.week_start)
    if found is None:
        raise ApiError(
            409, "no_active_goal", "Set a nutrition goal first: the plan is built on its targets."
        )
    target, days = found
    diet_type = await _diet_type(session, user_id)
    foods = await _planner_foods(session)
    seed_value = body.week_start.toordinal() + UUID(str(user_id)).int % 997
    plan = diet.generate(foods, _portions(), _request(body, diet_type, seed_value), days, cfg)
    row = DietPlan(
        user_id=user_id,
        calorie_target_id=target.id,
        week_start=body.week_start,
        constraints=body.model_dump(mode="json") | {"diet_type": diet_type},
        day_targets=[_macros_dict(m) for m in days],
        generator_version=diet.GENERATOR_VERSION,
        status="proposed",
    )
    session.add(row)
    await session.flush()
    for day in plan.days:
        for meal in day.meals:
            meal_row = DietPlanMeal(
                diet_plan_id=row.id,
                day_index=day.index,
                position=meal.position,
                meal_slot=meal.slot,
            )
            session.add(meal_row)
            await session.flush()
            for i, item in enumerate(meal.items):
                session.add(
                    DietPlanItem(
                        diet_plan_meal_id=meal_row.id,
                        food_item_id=UUID(item.food.id),
                        quantity_g=item.grams,
                        role=item.role,
                        position=i,
                    )
                )
    await session.commit()
    return await plan_out(session, row, cfg)


def _macros_dict(m: Macros) -> dict[str, float]:
    return {
        "calories_kcal": m.calories_kcal,
        "protein_g": m.protein_g,
        "fat_g": m.fat_g,
        "carbs_g": m.carbs_g,
        "fibre_g": m.fibre_g,
    }


def _measure(grams: float, servings: list[FoodServing]) -> str | None:
    pick = next((v for v in servings if v.is_default), None) or next(
        (v for v in servings if v.label == "katori"), None
    )
    if pick is None:
        return None
    count = round(grams / float(pick.grams) * 2) / 2
    return f"{count:g} {pick.label}" if count >= 0.5 else None


async def owned_plan(session: AsyncSession, user_id: UUID, plan_id: UUID) -> DietPlan:
    row = (
        await session.execute(
            select(DietPlan).where(DietPlan.id == plan_id, DietPlan.user_id == user_id)
        )
    ).scalar_one_or_none()
    if row is None:
        not_found()
    return row


async def _items(
    session: AsyncSession, plan_id: UUID
) -> list[tuple[DietPlanMeal, DietPlanItem, FoodItem]]:
    rows = await session.execute(
        select(DietPlanMeal, DietPlanItem, FoodItem)
        .join(DietPlanItem, DietPlanItem.diet_plan_meal_id == DietPlanMeal.id)
        .join(FoodItem, FoodItem.id == DietPlanItem.food_item_id)
        .where(DietPlanMeal.diet_plan_id == plan_id)
        .order_by(DietPlanMeal.day_index, DietPlanMeal.position, DietPlanItem.position)
    )
    return [(m, i, f) for m, i, f in rows.all()]


async def plan_out(session: AsyncSession, plan: DietPlan, cfg: ScienceDefaults) -> s.DietPlan:
    rows = await _items(session, plan.id)
    servings: dict[UUID, list[FoodServing]] = defaultdict(list)
    for v in (
        await session.execute(
            select(FoodServing).where(FoodServing.food_item_id.in_({f.id for _, _, f in rows}))
        )
    ).scalars():
        servings[v.food_item_id].append(v)
    meals: dict[UUID, tuple[DietPlanMeal, list[s.DietPlanItem], nu.Nutrients]] = {}
    for meal, item, food in rows:
        n = nu.for_grams(per_100g(food), float(item.quantity_g))
        entry = s.DietPlanItem(
            id=item.id,
            food_item_id=food.id,
            name=food.name,
            state=food.state,
            role=item.role,
            quantity_g=float(item.quantity_g),
            household_measure=_measure(float(item.quantity_g), servings[food.id]),
            nutrients=macros(n),
        )
        _, items, total = meals.get(meal.id, (meal, [], nu.Nutrients()))
        meals[meal.id] = (meal, [*items, entry], total + n)
    by_day: dict[int, nu.Nutrients] = defaultdict(nu.Nutrients)
    for meal, _, total in meals.values():
        by_day[meal.day_index] = by_day[meal.day_index] + total
    days = []
    for i, t in enumerate(plan.day_targets):
        target = Macros(
            t["calories_kcal"], t["protein_g"], t["fat_g"], t["carbs_g"], t.get("fibre_g", 0)
        )
        got = by_day.get(i, nu.Nutrients())
        days.append(
            s.DietPlanDay(
                day_index=i,
                target=s.MacroTargets(**_macros_dict(target)),
                totals=macros(got),
                within_tolerance=diet.within(got, target, cfg),
            )
        )
    constraints = _stored(plan)
    diet_type = plan.constraints.get("diet_type", "")
    present = {i.role for _, items, _ in meals.values() for i in items}
    meal_slots = diet._slots(constraints.meals_per_day)
    missing = sorted({r for _, roles in meal_slots for r in roles} - present)
    notes = []
    if not all(d.within_tolerance for d in days):
        notes.append(
            "Some days miss the targets: the foods left after your filters cannot reach "
            "them within portion limits. Adding a meal or a snack usually helps."
        )
    if missing:
        notes.append(f"No food fits these meal parts with your filters: {', '.join(missing)}.")
    if "halal" in constraints.restrictions:
        notes.append(HALAL_NOTE)
    if diet_type == "vegan":
        notes.append("Vegans: vitamin B12 is worth discussing with a doctor or dietitian.")
    return s.DietPlan(
        id=plan.id,
        week_start=plan.week_start,
        status=plan.status,
        meals=[
            s.DietPlanMeal(
                day_index=m.day_index,
                position=m.position,
                meal_slot=m.meal_slot,
                items=items,
                totals=macros(total),
            )
            for m, items, total in meals.values()
        ],
        days=days,
        within_tolerance=all(d.within_tolerance for d in days),
        constraints=constraints,
        missing_roles=missing,
        notes=notes,
        generator_version=plan.generator_version,
    )


async def current(session: AsyncSession, user_id: UUID, cfg: ScienceDefaults) -> s.DietPlan | None:
    """The accepted plan, else the newest proposal."""
    row = (
        await session.execute(
            select(DietPlan)
            .where(DietPlan.user_id == user_id, DietPlan.status != "archived")
            .order_by((DietPlan.status == "active").desc(), DietPlan.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return await plan_out(session, row, cfg) if row else None


async def activate(
    session: AsyncSession, user_id: UUID, plan_id: UUID, cfg: ScienceDefaults
) -> s.DietPlan:
    plan = await owned_plan(session, user_id, plan_id)
    if plan.status == "archived":
        raise ApiError(409, "plan_archived", "This plan was replaced. Generate a new one.")
    await session.execute(
        update(DietPlan)
        .where(DietPlan.user_id == user_id, DietPlan.status == "active", DietPlan.id != plan.id)
        .values(status="archived")
    )
    plan.status = "active"
    await session.commit()
    return await plan_out(session, plan, cfg)


async def shopping_list(
    session: AsyncSession, user_id: UUID, plan_id: UUID
) -> list[s.ShoppingItem]:
    plan = await owned_plan(session, user_id, plan_id)
    foods = await _planner_foods(session)
    by_id = {f.id: f for f in foods}
    items = tuple(
        diet.Item(by_id[str(f.id)], float(i.quantity_g), i.role)
        for _, i, f in await _items(session, plan.id)
        if str(f.id) in by_id
    )
    # The domain function only walks the items, so one flat day is enough.
    flat = diet.Plan(
        (diet.Day(0, (diet.Meal("all", 0, items),), nu.Nutrients(), Macros(0, 0, 0, 0, 0), True),),
        True,
    )
    bought_raw = {i.food.raw_id for i in items if i.food.raw_id and i.food.yield_factor}
    return [
        s.ShoppingItem(
            food_item_id=UUID(f.id),
            name=f.name,
            total_g=g,
            state=f.state,
            converted_from_cooked=f.id in bought_raw,
        )
        for f, g in diet.shopping_list(flat, by_id)
    ]


async def _item(
    session: AsyncSession, user_id: UUID, plan_id: UUID, item_id: UUID
) -> tuple[DietPlan, DietPlanItem, FoodItem]:
    plan = await owned_plan(session, user_id, plan_id)
    found = (
        await session.execute(
            select(DietPlanItem, FoodItem)
            .join(DietPlanMeal, DietPlanMeal.id == DietPlanItem.diet_plan_meal_id)
            .join(FoodItem, FoodItem.id == DietPlanItem.food_item_id)
            .where(DietPlanItem.id == item_id, DietPlanMeal.diet_plan_id == plan.id)
        )
    ).one_or_none()
    if found is None:
        not_found()
    return plan, found[0], found[1]


async def swap_options(
    session: AsyncSession, user_id: UUID, plan_id: UUID, item_id: UUID
) -> list[s.SwapOption]:
    """Foods for the same meal part that pass the plan's hard filters, sized to the same
    calories (within the role's portion limits), closest in protein first."""
    plan, item, current_food = await _item(session, user_id, plan_id, item_id)
    foods = await _planner_foods(session)
    req = _plan_request(plan)
    portion = _portions()[item.role]
    now = nu.for_grams(per_100g(current_food), float(item.quantity_g))
    options = []
    for f in foods:
        if f.id == str(current_food.id) or item.role not in f.roles or not diet.allowed(f, req):
            continue
        kcal_per_g = f.per_100g.energy_kcal / 100
        grams = now.energy_kcal / kcal_per_g if kcal_per_g else portion.max_g
        step = f.serving_g if f.plan_by_serving and f.serving_g else portion.step_g
        grams = min(portion.max_g, max(portion.min_g, step * max(1, round(grams / step))))
        n = nu.for_grams(f.per_100g, grams)
        options.append((abs(n.protein_g - now.protein_g), f.name, f, grams, n))
    options.sort(key=lambda o: (o[0], o[1]))
    return [
        s.SwapOption(food_item_id=UUID(f.id), name=f.name, quantity_g=g, nutrients=macros(n))
        for _, _, f, g, n in options[:SWAP_OPTIONS]
    ]


async def update_item(
    session: AsyncSession,
    user_id: UUID,
    plan_id: UUID,
    item_id: UUID,
    body: s.DietPlanItemUpdate,
    cfg: ScienceDefaults,
) -> s.DietPlan:
    plan, item, _ = await _item(session, user_id, plan_id, item_id)
    if plan.status == "archived":
        raise ApiError(409, "plan_archived", "This plan was replaced. Generate a new one.")
    if body.food_item_id is not None:
        if body.food_item_id != item.food_item_id and not await _passes(
            session, plan, item, body.food_item_id
        ):
            raise ApiError(
                422,
                "swap_not_allowed",
                "That food is not allowed by this plan's "
                "diet, allergen or restriction filters, or does not fit this part of "
                "the meal.",
            )
        item.food_item_id = body.food_item_id
    if body.quantity_g is not None:
        item.quantity_g = body.quantity_g  # type: ignore[assignment]
    await session.commit()
    return await plan_out(session, plan, cfg)


async def _passes(session: AsyncSession, plan: DietPlan, item: DietPlanItem, food_id: UUID) -> bool:
    foods = await _planner_foods(session)
    food = next((f for f in foods if f.id == str(food_id)), None)
    req = _plan_request(plan)
    return food is not None and item.role in food.roles and diet.allowed(food, req)
