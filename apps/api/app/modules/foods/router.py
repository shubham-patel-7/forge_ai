"""Food database, custom foods, recipes and saved meals. Implemented in M7."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import Field

from app.common.schemas import ApiModel, Cursor, Limit, Page
from app.deps import current_user
from app.errors import planned
from app.modules.nutrition.schemas import MacroTargets

M = "M7"
router = APIRouter(tags=["foods"], dependencies=[Depends(current_user)])

FoodState = Literal["raw", "cooked", "as_sold"]


class Serving(ApiModel):
    id: UUID
    label: str = Field(description="Household measure: roti, katori, cup, piece")
    grams: float = Field(gt=0)
    is_default: bool


class Nutrients100g(ApiModel):
    energy_kcal: float = Field(ge=0)
    protein_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)
    fibre_g: float | None = Field(default=None, ge=0)
    other: dict[str, float] = {}


class FoodSummary(ApiModel):
    id: UUID
    name: str
    brand: str | None
    state: FoodState
    energy_kcal_100g: float
    protein_g_100g: float
    is_custom: bool
    data_source: str


class Food(FoodSummary):
    per_100g: Nutrients100g
    servings: list[Serving]
    raw_counterpart_id: UUID | None
    yield_factor: float | None
    allergen_tags: list[str]
    diet_tags: list[str]
    energy_mismatch_flag: bool = Field(
        description="Stated energy differs from the Atwater value; flagged, not corrected"
    )
    attribution: str | None


class ServingInput(ApiModel):
    label: str
    grams: float = Field(gt=0)


class FoodCreate(ApiModel):
    name: str = Field(min_length=2, max_length=160)
    brand: str | None = None
    barcode: str | None = None
    state: FoodState = "as_sold"
    canonical_id: UUID | None = None
    per_100g: Nutrients100g
    servings: list[ServingInput] = []
    allergen_tags: list[str] = []


class FoodUpdate(ApiModel):
    name: str | None = None
    per_100g: Nutrients100g | None = None
    servings: list[ServingInput] | None = None
    allergen_tags: list[str] | None = None


class IngredientInput(ApiModel):
    food_item_id: UUID
    quantity_g: float = Field(gt=0)


class RecipeWrite(ApiModel):
    name: str = Field(min_length=2, max_length=160)
    servings: int = Field(ge=1)
    cooked_weight_g: float | None = Field(default=None, gt=0)
    ingredients: list[IngredientInput] = Field(min_length=1)


class Recipe(ApiModel):
    id: UUID
    name: str
    servings: int
    cooked_weight_g: float | None
    ingredients: list[IngredientInput]
    per_serving: MacroTargets = Field(description="Computed from ingredients in code")


class SavedMealWrite(ApiModel):
    name: str
    items: list[IngredientInput] = Field(min_length=1)


class SavedMeal(SavedMealWrite):
    id: UUID
    totals: MacroTargets


@router.get("/foods/search", response_model=Page[FoodSummary], summary="Search foods")
async def search_foods(
    q: str = Query(min_length=2, max_length=80),
    state: FoodState | None = None,
    region: str | None = None,
    cursor: Cursor = None,
    limit: Limit = 30,
) -> Page[FoodSummary]:
    planned(M)


@router.get("/foods/barcode/{code}", response_model=Food, summary="Barcode lookup")
async def barcode(code: str) -> Food:
    planned(M)


@router.post("/foods", response_model=Food, status_code=201, summary="Create a custom food")
async def create_food(body: FoodCreate) -> Food:
    planned(M)


@router.get("/foods/{food_id}", response_model=Food, summary="Food detail")
async def get_food(food_id: UUID) -> Food:
    planned(M)


@router.patch("/foods/{food_id}", response_model=Food, summary="Edit a custom food")
async def update_food(food_id: UUID, body: FoodUpdate) -> Food:
    planned(M)


@router.delete("/foods/{food_id}", status_code=204, summary="Soft-delete a custom food")
async def delete_food(food_id: UUID) -> None:
    planned(M)


@router.get("/recipes", response_model=Page[Recipe], summary="My recipes")
async def list_recipes(cursor: Cursor = None, limit: Limit = 30) -> Page[Recipe]:
    planned(M)


@router.post("/recipes", response_model=Recipe, status_code=201, summary="Create a recipe")
async def create_recipe(body: RecipeWrite) -> Recipe:
    planned(M)


@router.get("/recipes/{recipe_id}", response_model=Recipe, summary="Recipe detail")
async def get_recipe(recipe_id: UUID) -> Recipe:
    planned(M)


@router.put("/recipes/{recipe_id}", response_model=Recipe, summary="Replace a recipe")
async def put_recipe(recipe_id: UUID, body: RecipeWrite) -> Recipe:
    planned(M)


@router.delete("/recipes/{recipe_id}", status_code=204, summary="Delete a recipe")
async def delete_recipe(recipe_id: UUID) -> None:
    planned(M)


@router.get("/meals/saved", response_model=list[SavedMeal], summary="Saved meals")
async def list_saved_meals() -> list[SavedMeal]:
    planned(M)


@router.post("/meals/saved", response_model=SavedMeal, status_code=201, summary="Save a meal")
async def create_saved_meal(body: SavedMealWrite) -> SavedMeal:
    planned(M)


@router.delete("/meals/saved/{meal_id}", status_code=204, summary="Delete a saved meal")
async def delete_saved_meal(meal_id: UUID) -> None:
    planned(M)
