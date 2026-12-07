"""Food database, custom foods, barcode products, recipes and saved meals (M7, ADR 0015)."""

import base64
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import Float, Integer, and_, cast, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    BarcodeProduct,
    DataSource,
    FoodItem,
    FoodLog,
    FoodServing,
    Recipe,
    RecipeIngredient,
    SavedMeal,
    SavedMealItem,
    UserProfile,
)
from app.domain import nutrients as nu
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError, not_found
from app.modules.foods import off
from app.modules.foods import schemas as s
from app.modules.nutrition.schemas import MacroTargets

USER_SOURCE = {
    "name": "FORGE user-entered foods",
    "licence": "User content, private to the user who entered it",
    "attribution_text": "Entered by you.",
}
SEARCH_MIN_SIMILARITY = 0.15
RECENT_DAYS = 60


async def _source(session: AsyncSession, spec: Mapping[str, object]) -> DataSource:
    row = (
        await session.execute(select(DataSource).where(DataSource.name == spec["name"]))
    ).scalar_one_or_none()
    if row is None:
        row = DataSource(**spec)
        session.add(row)
        await session.flush()
    return row


def per_100g(row: FoodItem | BarcodeProduct) -> nu.Nutrients:
    return nu.Nutrients(
        float(row.energy_kcal_100g),
        float(row.protein_g_100g),
        float(row.fat_g_100g),
        float(row.carbs_g_100g),
        float(row.fibre_g_100g) if row.fibre_g_100g is not None else 0.0,
    )


def macros(n: nu.Nutrients) -> MacroTargets:
    r = n.rounded()
    return MacroTargets(
        calories_kcal=r.energy_kcal,
        protein_g=r.protein_g,
        fat_g=r.fat_g,
        carbs_g=r.carbs_g,
        fibre_g=r.fibre_g,
    )


def _visible(user_id: UUID):  # type: ignore[no-untyped-def]
    return and_(
        FoodItem.deleted_at.is_(None),
        or_(FoodItem.owner_user_id.is_(None), FoodItem.owner_user_id == user_id),
    )


async def visible_food(
    session: AsyncSession, user_id: UUID, food_id: UUID
) -> FoodItem | BarcodeProduct:
    """A canonical food, one of the user's own, or a cached barcode product. Else 404."""
    row = (
        await session.execute(select(FoodItem).where(FoodItem.id == food_id, _visible(user_id)))
    ).scalar_one_or_none()
    if row is not None:
        return row
    product = await session.get(BarcodeProduct, food_id)
    if product is None:
        not_found()
    return product


async def foods_by_id(
    session: AsyncSession, user_id: UUID, ids: Iterable[UUID]
) -> dict[UUID, FoodItem]:
    wanted = set(ids)
    rows = (
        await session.execute(select(FoodItem).where(FoodItem.id.in_(wanted), _visible(user_id)))
    ).scalars()
    found = {r.id: r for r in rows}
    if missing := wanted - set(found):
        raise ApiError(422, "unknown_food", f"Unknown food: {sorted(map(str, missing))[0]}.")
    return found


async def _servings(session: AsyncSession, ids: Sequence[UUID]) -> dict[UUID, list[FoodServing]]:
    out: dict[UUID, list[FoodServing]] = {i: [] for i in ids}
    if ids:
        rows = await session.execute(
            select(FoodServing)
            .where(FoodServing.food_item_id.in_(ids))
            .order_by(FoodServing.is_default.desc(), FoodServing.grams)
        )
        for r in rows.scalars():
            out[r.food_item_id].append(r)
    return out


async def _source_names(session: AsyncSession, ids: Iterable[UUID]) -> dict[UUID, DataSource]:
    rows = await session.execute(select(DataSource).where(DataSource.id.in_(set(ids))))
    return {r.id: r for r in rows.scalars()}


def summary(row: FoodItem | BarcodeProduct, source: DataSource) -> s.FoodSummary:
    product = isinstance(row, BarcodeProduct)
    return s.FoodSummary(
        id=row.id,
        name=row.name,
        brand=row.brand,
        state="as_sold" if product else row.state,  # type: ignore[union-attr]
        energy_kcal_100g=float(row.energy_kcal_100g),
        protein_g_100g=float(row.protein_g_100g),
        is_custom=not product and row.owner_user_id is not None,  # type: ignore[union-attr]
        data_source=source.name,
        kind="barcode_product" if product else "food",
    )


async def detail(session: AsyncSession, row: FoodItem | BarcodeProduct) -> s.Food:
    source = (await _source_names(session, [row.data_source_id]))[row.data_source_id]
    n = per_100g(row)
    base = summary(row, source).model_dump()
    common = {
        "per_100g": s.Nutrients100g(
            energy_kcal=n.energy_kcal,
            protein_g=n.protein_g,
            fat_g=n.fat_g,
            carbs_g=n.carbs_g,
            fibre_g=row.fibre_g_100g and float(row.fibre_g_100g),
            other=getattr(row, "nutrients_100g", {}) or {},
        ),
        "allergen_tags": list(row.allergen_tags),
        "energy_mismatch_flag": row.energy_mismatch_flag,
        "attribution": source.attribution_text,
    }
    if isinstance(row, BarcodeProduct):
        servings = (
            [s.Serving(id=None, label="serving", grams=float(row.serving_g), is_default=True)]
            if row.serving_g
            else []
        )
        return s.Food(
            **base,
            **common,
            servings=servings,
            raw_counterpart_id=None,
            yield_factor=None,
            diet_tags=[],
        )
    rows = (await _servings(session, [row.id]))[row.id]
    return s.Food(
        **base,
        **common,
        servings=[
            s.Serving(
                id=v.id,
                label=v.label,
                grams=float(v.grams),
                is_default=v.is_default,
                is_draft=v.is_draft,
            )
            for v in rows
        ],
        raw_counterpart_id=row.raw_counterpart_id,
        yield_factor=float(row.yield_factor) if row.yield_factor is not None else None,
        diet_tags=[row.diet_class] if row.diet_class else [],
    )


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode()


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(0, int(base64.urlsafe_b64decode(cursor.encode()).decode()))
    except ValueError:
        raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None


async def search(
    session: AsyncSession,
    user_id: UUID,
    q: str,
    state: str | None,
    region: str | None,
    cursor: str | None,
    limit: int,
) -> tuple[list[s.FoodSummary], str | None]:
    """Trigram match on the name; foods you log often and foods from your region rank higher."""
    term = q.strip()
    if region is None:
        region = (
            await session.execute(select(UserProfile.region).where(UserProfile.user_id == user_id))
        ).scalar_one_or_none()
    since = datetime.now(UTC) - timedelta(days=RECENT_DAYS)
    logged = (
        select(FoodLog.food_item_id, func.count().label("n"))
        .where(
            FoodLog.user_id == user_id, FoodLog.deleted_at.is_(None), FoodLog.created_at >= since
        )
        .group_by(FoodLog.food_item_id)
        .subquery()
    )
    similarity = func.similarity(FoodItem.name, term)
    score = (
        similarity
        + func.coalesce(cast(func.least(logged.c.n, 5), Float) * 0.06, 0.0)
        + func.coalesce(cast(cast(FoodItem.region == (region or ""), Integer), Float) * 0.05, 0.0)
        + cast(cast(FoodItem.name.ilike(f"{term}%"), Integer), Float) * 0.2
    )
    stmt = (
        select(FoodItem)
        .outerjoin(logged, logged.c.food_item_id == FoodItem.id)
        .where(
            _visible(user_id),
            or_(similarity >= SEARCH_MIN_SIMILARITY, FoodItem.name.ilike(f"%{term}%")),
        )
        .order_by(score.desc(), FoodItem.name, FoodItem.id)
    )
    if state is not None:
        stmt = stmt.where(FoodItem.state == state)
    start = _offset(cursor)
    rows = list((await session.execute(stmt.offset(start).limit(limit + 1))).scalars())
    sources = await _source_names(session, [r.data_source_id for r in rows])
    page = [summary(r, sources[r.data_source_id]) for r in rows[:limit]]
    return page, _cursor(start + limit) if len(rows) > limit else None


async def recent(session: AsyncSession, user_id: UUID, limit: int = 20) -> list[s.RecentFood]:
    since = datetime.now(UTC) - timedelta(days=RECENT_DAYS)
    rows = (
        await session.execute(
            select(FoodLog.food_item_id, func.count(), func.max(FoodLog.created_at))
            .where(
                FoodLog.user_id == user_id,
                FoodLog.deleted_at.is_(None),
                FoodLog.food_item_id.is_not(None),
                FoodLog.created_at >= since,
            )
            .group_by(FoodLog.food_item_id)
            .order_by(func.count().desc(), func.max(FoodLog.created_at).desc())
            .limit(limit)
        )
    ).all()
    foods = {
        r.id: r
        for r in (
            await session.execute(
                select(FoodItem).where(FoodItem.id.in_([r[0] for r in rows]), _visible(user_id))
            )
        ).scalars()
    }
    sources = await _source_names(session, [f.data_source_id for f in foods.values()])
    out = []
    for food_id, n, last_at in rows:
        if food_id not in foods:
            continue
        last = (
            await session.execute(
                select(FoodLog.quantity_g).where(
                    FoodLog.user_id == user_id,
                    FoodLog.food_item_id == food_id,
                    FoodLog.created_at == last_at,
                )
            )
        ).scalar_one_or_none()
        food = foods[food_id]
        out.append(
            s.RecentFood(
                food=summary(food, sources[food.data_source_id]),
                times_logged=n,
                last_quantity_g=float(last or 100),
            )
        )
    return out


async def barcode(session: AsyncSession, user_id: UUID, code: str, cfg: ScienceDefaults) -> s.Food:
    """Your own food with this barcode, else the cached product, else Open Food Facts."""
    if not code.isdigit() or not 8 <= len(code) <= 14:
        raise ApiError(422, "invalid_barcode", "A barcode is 8 to 14 digits.")
    own = (
        await session.execute(
            select(FoodItem).where(FoodItem.barcode == code, _visible(user_id)).limit(1)
        )
    ).scalar_one_or_none()
    if own is not None:
        return await detail(session, own)
    product = (
        await session.execute(select(BarcodeProduct).where(BarcodeProduct.barcode == code))
    ).scalar_one_or_none()
    if product is None:
        try:
            found = await off.lookup(code)
        except off.OffUnavailableError:
            raise ApiError(
                503,
                "lookup_unavailable",
                "Barcode lookup is unavailable right now. Search by name or add the food yourself.",
            ) from None
        if found is None:
            raise ApiError(
                404, "barcode_not_found", "No product with that barcode. Add it as your own food."
            )
        source = await _source(session, off.SOURCE)
        n = nu.Nutrients(
            found.energy_kcal, found.protein_g, found.fat_g, found.carbs_g, found.fibre_g or 0
        )
        product = BarcodeProduct(
            data_source_id=source.id,
            barcode=code,
            name=found.name,
            brand=found.brand,
            energy_kcal_100g=found.energy_kcal,
            protein_g_100g=found.protein_g,
            fat_g_100g=found.fat_g,
            carbs_g_100g=found.carbs_g,
            fibre_g_100g=found.fibre_g,
            serving_g=found.serving_g if found.serving_g and found.serving_g > 0 else None,
            allergen_tags=list(found.allergens),
            energy_mismatch_flag=nu.energy_mismatch(n, cfg),
            fetched_at=datetime.now(UTC),
        )
        session.add(product)
        try:
            await session.commit()
        except IntegrityError:  # two lookups of one code at once: keep the first
            await session.rollback()
            product = (
                await session.execute(select(BarcodeProduct).where(BarcodeProduct.barcode == code))
            ).scalar_one()
    return await detail(session, product)


# --- custom foods ---------------------------------------------------------------------------


async def _own(session: AsyncSession, user_id: UUID, food_id: UUID) -> FoodItem:
    row = (
        await session.execute(
            select(FoodItem).where(
                FoodItem.id == food_id,
                FoodItem.owner_user_id == user_id,
                FoodItem.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        not_found()
    return row


def _set_nutrients(row: FoodItem, n: s.Nutrients100g, cfg: ScienceDefaults) -> None:
    if n.protein_g + n.fat_g + n.carbs_g > 100:
        raise ApiError(
            422,
            "invalid_nutrients",
            "Protein, fat and carbohydrate add up to more than 100 g per 100 g.",
        )
    row.energy_kcal_100g, row.protein_g_100g = n.energy_kcal, n.protein_g  # type: ignore[assignment]
    row.fat_g_100g, row.carbs_g_100g = n.fat_g, n.carbs_g  # type: ignore[assignment]
    row.fibre_g_100g = n.fibre_g  # type: ignore[assignment]
    row.nutrients_100g = dict(n.other)
    row.energy_mismatch_flag = nu.energy_mismatch(
        nu.Nutrients(n.energy_kcal, n.protein_g, n.fat_g, n.carbs_g), cfg
    )


async def _replace_servings(
    session: AsyncSession, food_id: UUID, servings: Sequence[s.ServingInput]
) -> None:
    await session.execute(delete(FoodServing).where(FoodServing.food_item_id == food_id))
    labels = [v.label.strip() for v in servings]
    if len(set(labels)) != len(labels):
        raise ApiError(422, "duplicate_serving", "Each serving needs its own name.")
    for i, v in enumerate(servings):
        session.add(
            FoodServing(food_item_id=food_id, label=labels[i], grams=v.grams, is_default=i == 0)
        )


async def create_food(
    session: AsyncSession, user_id: UUID, body: s.FoodCreate, cfg: ScienceDefaults
) -> s.Food:
    if body.canonical_id is not None:
        await foods_by_id(session, user_id, [body.canonical_id])
    source = await _source(session, USER_SOURCE)
    row = FoodItem(
        owner_user_id=user_id,
        canonical_id=body.canonical_id,
        data_source_id=source.id,
        name=body.name.strip(),
        brand=body.brand,
        barcode=body.barcode,
        state=body.state,
        allergen_tags=sorted(set(body.allergen_tags)),
        review_status="user_entered",
    )
    _set_nutrients(row, body.per_100g, cfg)
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise ApiError(409, "duplicate_food", "You already have a food with that name.") from None
    await _replace_servings(session, row.id, body.servings)
    await session.commit()
    return await detail(session, row)


async def update_food(
    session: AsyncSession, user_id: UUID, food_id: UUID, body: s.FoodUpdate, cfg: ScienceDefaults
) -> s.Food:
    """Edits never change history: logged entries keep the nutrients they were logged with."""
    row = await _own(session, user_id, food_id)
    if body.name is not None:
        row.name = body.name.strip()
    if body.per_100g is not None:
        _set_nutrients(row, body.per_100g, cfg)
    if body.allergen_tags is not None:
        row.allergen_tags = sorted(set(body.allergen_tags))
    if body.servings is not None:
        await _replace_servings(session, row.id, body.servings)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ApiError(409, "duplicate_food", "You already have a food with that name.") from None
    await session.refresh(row)
    return await detail(session, row)


async def delete_food(session: AsyncSession, user_id: UUID, food_id: UUID) -> None:
    row = await _own(session, user_id, food_id)
    row.deleted_at = datetime.now(UTC)
    await session.commit()


# --- recipes and saved meals ----------------------------------------------------------------


async def _ingredients(
    session: AsyncSession, user_id: UUID, items: Sequence[s.IngredientInput]
) -> list[tuple[FoodItem, float]]:
    foods = await foods_by_id(session, user_id, [i.food_item_id for i in items])
    return [(foods[i.food_item_id], i.quantity_g) for i in items]


def recipe_nutrients(
    recipe: Recipe, parts: Sequence[tuple[FoodItem, float]]
) -> tuple[nu.Nutrients, nu.Nutrients | None]:
    cooked = float(recipe.cooked_weight_g) if recipe.cooked_weight_g is not None else None
    return nu.recipe([(per_100g(f), g) for f, g in parts], recipe.servings, cooked)


async def _recipe_parts(session: AsyncSession, recipe_id: UUID) -> list[tuple[FoodItem, float]]:
    rows = await session.execute(
        select(FoodItem, RecipeIngredient.quantity_g)
        .join(RecipeIngredient, RecipeIngredient.food_item_id == FoodItem.id)
        .where(RecipeIngredient.recipe_id == recipe_id)
        .order_by(RecipeIngredient.position)
    )
    return [(f, float(q)) for f, q in rows.all()]


async def owned_recipe(session: AsyncSession, user_id: UUID, recipe_id: UUID) -> Recipe:
    row = (
        await session.execute(
            select(Recipe).where(
                Recipe.id == recipe_id, Recipe.user_id == user_id, Recipe.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if row is None:
        not_found()
    return row


async def recipe_out(session: AsyncSession, recipe: Recipe) -> s.Recipe:
    parts = await _recipe_parts(session, recipe.id)
    per_serving, per_100 = recipe_nutrients(recipe, parts)
    return s.Recipe(
        id=recipe.id,
        name=recipe.name,
        servings=recipe.servings,
        cooked_weight_g=float(recipe.cooked_weight_g) if recipe.cooked_weight_g else None,
        ingredients=[
            s.Ingredient(food_item_id=f.id, quantity_g=g, name=f.name, state=f.state)
            for f, g in parts
        ],
        per_serving=macros(per_serving),
        per_100g_cooked=macros(per_100) if per_100 else None,
    )


async def write_recipe(
    session: AsyncSession, user_id: UUID, body: s.RecipeWrite, recipe_id: UUID | None = None
) -> s.Recipe:
    parts = await _ingredients(session, user_id, body.ingredients)
    if recipe_id is None:
        recipe = Recipe(
            user_id=user_id,
            name=body.name.strip(),
            servings=body.servings,
            cooked_weight_g=body.cooked_weight_g,
        )
        session.add(recipe)
        await session.flush()
    else:
        recipe = await owned_recipe(session, user_id, recipe_id)
        recipe.name, recipe.servings = body.name.strip(), body.servings
        recipe.cooked_weight_g = body.cooked_weight_g  # type: ignore[assignment]
        await session.execute(
            delete(RecipeIngredient).where(RecipeIngredient.recipe_id == recipe.id)
        )
    for i, (food, grams) in enumerate(parts):
        session.add(
            RecipeIngredient(
                recipe_id=recipe.id, food_item_id=food.id, quantity_g=grams, position=i
            )
        )
    await session.commit()
    await session.refresh(recipe)
    return await recipe_out(session, recipe)


async def list_recipes(
    session: AsyncSession, user_id: UUID, cursor: str | None, limit: int
) -> tuple[list[s.Recipe], str | None]:
    start = _offset(cursor)
    rows = list(
        (
            await session.execute(
                select(Recipe)
                .where(Recipe.user_id == user_id, Recipe.deleted_at.is_(None))
                .order_by(Recipe.name, Recipe.id)
                .offset(start)
                .limit(limit + 1)
            )
        ).scalars()
    )
    out = [await recipe_out(session, r) for r in rows[:limit]]
    return out, _cursor(start + limit) if len(rows) > limit else None


async def delete_recipe(session: AsyncSession, user_id: UUID, recipe_id: UUID) -> None:
    row = await owned_recipe(session, user_id, recipe_id)
    row.deleted_at = datetime.now(UTC)
    await session.commit()


async def _meal_out(session: AsyncSession, meal: SavedMeal) -> s.SavedMeal:
    rows = (
        await session.execute(
            select(FoodItem, SavedMealItem.quantity_g)
            .join(SavedMealItem, SavedMealItem.food_item_id == FoodItem.id)
            .where(SavedMealItem.saved_meal_id == meal.id)
            .order_by(SavedMealItem.position)
        )
    ).all()
    total = nu.total(nu.for_grams(per_100g(f), float(q)) for f, q in rows)
    return s.SavedMeal(
        id=meal.id,
        name=meal.name,
        items=[
            s.Ingredient(food_item_id=f.id, quantity_g=float(q), name=f.name, state=f.state)
            for f, q in rows
        ],
        totals=macros(total),
    )


async def list_saved_meals(session: AsyncSession, user_id: UUID) -> list[s.SavedMeal]:
    rows = (
        await session.execute(
            select(SavedMeal).where(SavedMeal.user_id == user_id).order_by(SavedMeal.name)
        )
    ).scalars()
    return [await _meal_out(session, m) for m in rows]


async def create_saved_meal(
    session: AsyncSession, user_id: UUID, body: s.SavedMealWrite
) -> s.SavedMeal:
    parts = await _ingredients(session, user_id, body.items)
    meal = SavedMeal(user_id=user_id, name=body.name.strip())
    session.add(meal)
    await session.flush()
    for i, (food, grams) in enumerate(parts):
        session.add(
            SavedMealItem(saved_meal_id=meal.id, food_item_id=food.id, quantity_g=grams, position=i)
        )
    await session.commit()
    return await _meal_out(session, meal)


async def delete_saved_meal(session: AsyncSession, user_id: UUID, meal_id: UUID) -> None:
    result = await session.execute(
        delete(SavedMeal)
        .where(SavedMeal.id == meal_id, SavedMeal.user_id == user_id)
        .returning(SavedMeal.id)
    )
    if result.scalar_one_or_none() is None:
        not_found()
    await session.commit()
