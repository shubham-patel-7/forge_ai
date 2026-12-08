"""Food database, custom foods, recipes and saved meals (M7, ADR 0015)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.common.schemas import Cursor, Limit, Page
from app.deps import CurrentUser, SessionDep, SettingsDep, current_user
from app.domain.science_config import ScienceDefaults
from app.modules.foods import service
from app.modules.foods.schemas import (
    Food,
    FoodCreate,
    FoodState,
    FoodSummary,
    FoodUpdate,
    RecentFood,
    Recipe,
    RecipeWrite,
    SavedMeal,
    SavedMealWrite,
)
from app.ratelimit import get_rate_limiter
from app.science import get_science_defaults

router = APIRouter(tags=["foods"], dependencies=[Depends(current_user)])
ScienceDep = Annotated[ScienceDefaults, Depends(get_science_defaults)]


@router.get(
    "/foods/search",
    response_model=Page[FoodSummary],
    summary="Search foods",
    description="Trigram match on the name. Foods you log often and foods from your region "
    "rank higher. Raw and cooked are separate foods: pick the one you weighed.",
)
async def search_foods(
    ctx: CurrentUser,
    session: SessionDep,
    q: str = Query(min_length=2, max_length=80),
    state: FoodState | None = None,
    region: str | None = Query(default=None, max_length=40),
    cursor: Cursor = None,
    limit: Limit = 30,
) -> Page[FoodSummary]:
    items, nxt = await service.search(session, ctx.user_id, q, state, region, cursor, limit)
    return Page[FoodSummary](items=items, next_cursor=nxt)


@router.get("/foods/recent", response_model=list[RecentFood], summary="Foods you log most")
async def recent_foods(ctx: CurrentUser, session: SessionDep) -> list[RecentFood]:
    return await service.recent(session, ctx.user_id)


@router.get(
    "/foods/barcode/{code}",
    response_model=Food,
    summary="Barcode lookup",
    description="Your own foods first, then Open Food Facts (ODbL; only the barcode is sent). "
    "404 `barcode_not_found` when no product has the core nutrients.",
)
async def barcode(
    code: str, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep, settings: SettingsDep
) -> Food:
    # each unknown code is a request to Open Food Facts on our behalf: cap it per person
    await get_rate_limiter().check(
        "barcode", str(ctx.user_id), settings.rate_limit_barcode_per_hour, 3600
    )
    return await service.barcode(session, ctx.user_id, code, cfg)


@router.post("/foods", response_model=Food, status_code=201, summary="Create a custom food")
async def create_food(
    body: FoodCreate, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> Food:
    return await service.create_food(session, ctx.user_id, body, cfg)


@router.get("/foods/{food_id}", response_model=Food, summary="Food detail")
async def get_food(food_id: UUID, ctx: CurrentUser, session: SessionDep) -> Food:
    return await service.detail(session, await service.visible_food(session, ctx.user_id, food_id))


@router.patch("/foods/{food_id}", response_model=Food, summary="Edit a custom food")
async def update_food(
    food_id: UUID, body: FoodUpdate, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> Food:
    return await service.update_food(session, ctx.user_id, food_id, body, cfg)


@router.delete("/foods/{food_id}", status_code=204, summary="Soft-delete a custom food")
async def delete_food(food_id: UUID, ctx: CurrentUser, session: SessionDep) -> None:
    await service.delete_food(session, ctx.user_id, food_id)


@router.get("/recipes", response_model=Page[Recipe], summary="My recipes")
async def list_recipes(
    ctx: CurrentUser, session: SessionDep, cursor: Cursor = None, limit: Limit = 30
) -> Page[Recipe]:
    items, nxt = await service.list_recipes(session, ctx.user_id, cursor, limit)
    return Page[Recipe](items=items, next_cursor=nxt)


@router.post("/recipes", response_model=Recipe, status_code=201, summary="Create a recipe")
async def create_recipe(body: RecipeWrite, ctx: CurrentUser, session: SessionDep) -> Recipe:
    return await service.write_recipe(session, ctx.user_id, body)


@router.get("/recipes/{recipe_id}", response_model=Recipe, summary="Recipe detail")
async def get_recipe(recipe_id: UUID, ctx: CurrentUser, session: SessionDep) -> Recipe:
    return await service.recipe_out(
        session, await service.owned_recipe(session, ctx.user_id, recipe_id)
    )


@router.put("/recipes/{recipe_id}", response_model=Recipe, summary="Replace a recipe")
async def put_recipe(
    recipe_id: UUID, body: RecipeWrite, ctx: CurrentUser, session: SessionDep
) -> Recipe:
    return await service.write_recipe(session, ctx.user_id, body, recipe_id)


@router.delete("/recipes/{recipe_id}", status_code=204, summary="Delete a recipe")
async def delete_recipe(recipe_id: UUID, ctx: CurrentUser, session: SessionDep) -> None:
    await service.delete_recipe(session, ctx.user_id, recipe_id)


@router.get("/meals/saved", response_model=list[SavedMeal], summary="Saved meals")
async def list_saved_meals(ctx: CurrentUser, session: SessionDep) -> list[SavedMeal]:
    return await service.list_saved_meals(session, ctx.user_id)


@router.post("/meals/saved", response_model=SavedMeal, status_code=201, summary="Save a meal")
async def create_saved_meal(
    body: SavedMealWrite, ctx: CurrentUser, session: SessionDep
) -> SavedMeal:
    return await service.create_saved_meal(session, ctx.user_id, body)


@router.delete("/meals/saved/{meal_id}", status_code=204, summary="Delete a saved meal")
async def delete_saved_meal(meal_id: UUID, ctx: CurrentUser, session: SessionDep) -> None:
    await service.delete_saved_meal(session, ctx.user_id, meal_id)
