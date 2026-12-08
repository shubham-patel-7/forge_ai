"""Food logging, complete-day flags and intake summaries (M7, ADR 0015).

Writes are idempotent: the client sends its own entry id and a `client_op_id`, so a retry
returns the first result (rule 5). Each entry freezes its nutrients at log time (rule 6).
"""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.time import local_today, zone
from app.db.models import BarcodeProduct, FoodLog, FoodServing, NutritionDay
from app.domain import nutrients as nu
from app.errors import ApiError, not_found
from app.modules.foods import service as foods
from app.modules.nutrition import schemas as s
from app.modules.nutrition import targets
from app.sync import record_change

KEYS = ("energy_kcal", "protein_g", "fat_g", "carbs_g", "fibre_g")


def _snapshot(n: nu.Nutrients) -> dict[str, float]:
    r = n.rounded(2)
    return {k: getattr(r, k) for k in KEYS}


def _as_macros(snap: dict[str, float]) -> s.MacroTargets:
    return s.MacroTargets(
        calories_kcal=round(snap["energy_kcal"], 1),
        protein_g=round(snap["protein_g"], 1),
        fat_g=round(snap["fat_g"], 1),
        carbs_g=round(snap["carbs_g"], 1),
        fibre_g=round(snap.get("fibre_g", 0.0), 1),
    )


def _out(row: FoodLog) -> s.FoodLog:
    return s.FoodLog(
        id=row.id,
        local_date=row.local_date,
        meal_slot=row.meal_slot,
        food_item_id=row.food_item_id,
        name=row.name,
        quantity_g=float(row.quantity_g),
        serving_label=row.serving_label,
        serving_count=float(row.serving_count) if row.serving_count is not None else None,
        nutrients=_as_macros(row.nutrient_snapshot),
        logged_at=row.created_at,
    )


def _check_date(local_date: date, timezone: str) -> None:
    zone(timezone)  # unknown zones are a 422
    today = local_today(timezone)
    if not today - timedelta(days=60) <= local_date <= today + timedelta(days=1):
        raise ApiError(422, "invalid_date", "Food can be logged for today or the last 60 days.")


async def _resolve(
    session: AsyncSession, user_id: UUID, body: s.FoodLogInput
) -> tuple[dict[str, UUID | None], str, nu.Nutrients, str | None]:
    """(source columns, name, nutrients for the quantity, serving label)."""
    if (body.food_item_id is None) == (body.recipe_id is None):
        raise ApiError(422, "one_source", "Log either a food or a recipe.")
    if body.recipe_id is not None:
        recipe = await foods.owned_recipe(session, user_id, body.recipe_id)
        per_serving, per_100 = foods.recipe_nutrients(
            recipe, await foods._recipe_parts(session, recipe.id)
        )
        if body.serving_count is not None:
            n, label = per_serving.scaled(body.serving_count), "serving"
        elif per_100 is not None:
            n, label = nu.for_grams(per_100, body.quantity_g), None
        else:
            raise ApiError(
                422,
                "recipe_needs_servings",
                "This recipe has no cooked weight, so log it in servings.",
            )
        return {"recipe_id": recipe.id}, recipe.name, n, label
    assert body.food_item_id is not None
    food = await foods.visible_food(session, user_id, body.food_item_id)
    label = None
    if body.serving_id is not None:
        serving = await session.get(FoodServing, body.serving_id)
        if serving is None or serving.food_item_id != food.id:
            raise ApiError(422, "unknown_serving", "That serving does not belong to this food.")
        label = serving.label
    n = nu.for_grams(foods.per_100g(food), body.quantity_g)
    column = "barcode_product_id" if isinstance(food, BarcodeProduct) else "food_item_id"
    name = f"{food.name} ({food.brand})" if food.brand else food.name
    return {column: food.id}, name, n, label


async def create(
    session: AsyncSession, user_id: UUID, body: s.FoodLogInput
) -> tuple[s.FoodLog, bool]:
    """(entry, created). A repeated client_op_id or id returns the original entry."""
    existing = (
        await session.execute(
            select(FoodLog).where(
                FoodLog.user_id == user_id, FoodLog.client_op_id == body.client_op_id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return _out(existing), False
    same_id = await session.get(FoodLog, body.id)
    if same_id is not None:
        if same_id.user_id != user_id:
            raise ApiError(409, "id_conflict", "That id is already in use.")
        return _out(same_id), False
    _check_date(body.local_date, body.timezone)
    columns, name, n, label = await _resolve(session, user_id, body)
    row = FoodLog(
        id=body.id,
        user_id=user_id,
        client_op_id=body.client_op_id,
        local_date=body.local_date,
        timezone=body.timezone,
        meal_slot=body.meal_slot,
        name=name,
        quantity_g=body.quantity_g,
        serving_id=body.serving_id,
        serving_label=label,
        serving_count=body.serving_count,
        nutrient_snapshot=_snapshot(n),
        entry_method=body.entry_method,
        **columns,
    )
    session.add(row)
    record_change(session, user_id, "food_log", row.id, row.local_date)
    try:
        await session.commit()
    except IntegrityError:  # the same op raced in twice: answer with the stored one
        await session.rollback()
        again = (
            await session.execute(
                select(FoodLog).where(
                    FoodLog.user_id == user_id, FoodLog.client_op_id == body.client_op_id
                )
            )
        ).scalar_one_or_none()
        if again is None:
            raise ApiError(409, "id_conflict", "That id is already in use.") from None
        return _out(again), False
    await session.refresh(row)
    return _out(row), True


async def _own(session: AsyncSession, user_id: UUID, entry_id: UUID) -> FoodLog:
    row = (
        await session.execute(
            select(FoodLog).where(
                FoodLog.id == entry_id, FoodLog.user_id == user_id, FoodLog.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if row is None:
        not_found()
    return row


async def update(
    session: AsyncSession, user_id: UUID, entry_id: UUID, body: s.FoodLogUpdate
) -> s.FoodLog:
    """A new quantity scales the frozen snapshot; the food's current values are not re-read."""
    row = await _own(session, user_id, entry_id)
    if body.meal_slot is not None:
        row.meal_slot = body.meal_slot
    if body.quantity_g is not None and float(row.quantity_g) != body.quantity_g:
        factor = body.quantity_g / float(row.quantity_g)
        row.nutrient_snapshot = {k: round(v * factor, 2) for k, v in row.nutrient_snapshot.items()}
        row.quantity_g = body.quantity_g  # type: ignore[assignment]
    if body.serving_count is not None:
        row.serving_count = body.serving_count  # type: ignore[assignment]
    record_change(session, user_id, "food_log", row.id, row.local_date)
    await session.commit()
    await session.refresh(row)
    return _out(row)


async def delete(session: AsyncSession, user_id: UUID, entry_id: UUID) -> None:
    row = await _own(session, user_id, entry_id)
    row.deleted_at = datetime.now(UTC)
    record_change(session, user_id, "food_log", row.id, row.local_date)
    await session.commit()


async def _entries(session: AsyncSession, user_id: UUID, start: date, end: date) -> list[FoodLog]:
    return list(
        (
            await session.execute(
                select(FoodLog)
                .where(
                    FoodLog.user_id == user_id,
                    FoodLog.deleted_at.is_(None),
                    FoodLog.local_date.between(start, end),
                )
                .order_by(FoodLog.local_date, FoodLog.created_at)
            )
        ).scalars()
    )


def _sum(rows: list[FoodLog]) -> dict[str, float]:
    total = dict.fromkeys(KEYS, 0.0)
    for r in rows:
        for k in KEYS:
            total[k] += r.nutrient_snapshot.get(k, 0.0)
    return total


async def intake_by_day(
    session: AsyncSession, user_id: UUID, start: date, end: date
) -> dict[date, float]:
    by_day: dict[date, list[FoodLog]] = defaultdict(list)
    for r in await _entries(session, user_id, start, end):
        by_day[r.local_date].append(r)
    return {d: _sum(rows)["energy_kcal"] for d, rows in by_day.items()}


async def day(session: AsyncSession, user_id: UUID, local_date: date) -> s.DayLog:
    rows = await _entries(session, user_id, local_date, local_date)
    status = (
        await session.execute(
            select(NutritionDay).where(
                NutritionDay.user_id == user_id, NutritionDay.local_date == local_date
            )
        )
    ).scalar_one_or_none()
    found = await targets.macros_for_day(session, user_id, local_date)
    return s.DayLog(
        local_date=local_date,
        complete_logged_day=bool(status and status.complete_logged_day),
        entries=[_out(r) for r in rows],
        totals=_as_macros(_sum(rows)),
        targets=found[0] if found else None,
    )


async def set_day_status(
    session: AsyncSession, user_id: UUID, local_date: date, body: s.DayStatusInput
) -> None:
    _check_date(local_date, body.timezone)
    values = {
        "timezone": body.timezone,
        "complete_logged_day": body.complete_logged_day,
        "excluded_from_maintenance": body.excluded_from_maintenance,
        "cycle_phase": body.cycle_phase,
    }
    await session.execute(
        insert(NutritionDay)
        .values(user_id=user_id, local_date=local_date, **values)
        .on_conflict_do_update(index_elements=["user_id", "local_date"], set_=values)
    )
    record_change(session, user_id, "food_log", None, local_date)
    await session.commit()


async def summary(
    session: AsyncSession, user_id: UUID, start: date, end: date
) -> s.NutritionSummary:
    if end < start or (end - start).days > 92:
        raise ApiError(422, "invalid_range", "Choose a range of up to 92 days.")
    rows = await _entries(session, user_id, start, end)
    complete = {
        d.local_date
        for d in (
            await session.execute(
                select(NutritionDay).where(
                    NutritionDay.user_id == user_id,
                    NutritionDay.local_date.between(start, end),
                    NutritionDay.complete_logged_day.is_(True),
                )
            )
        ).scalars()
    }
    logged = {r.local_date for r in rows}
    complete_rows = [r for r in rows if r.local_date in complete]
    average = None
    if complete:
        total = _sum(complete_rows)
        average = _as_macros({k: v / len(complete) for k, v in total.items()})
    near = 0
    for d in sorted(complete):
        found = await targets.macros_for_day(session, user_id, d)
        eaten = sum(r.nutrient_snapshot["energy_kcal"] for r in complete_rows if r.local_date == d)
        if found and abs(eaten - found[0].calories_kcal) <= 0.1 * found[0].calories_kcal:
            near += 1
    return s.NutritionSummary(
        from_date=start,
        to_date=end,
        average_intake=average,
        complete_days=len(complete),
        logged_days=len(logged),
        adherence_pct=round(100 * near / len(complete), 1) if complete else None,
    )
