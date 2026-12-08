"""Food database schemas (M7). Nutrients are per 100 g in the food's own state."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from app.common.schemas import ApiModel
from app.modules.nutrition.schemas import Allergen, MacroTargets

FoodState = Literal["raw", "cooked", "as_sold"]


class Serving(ApiModel):
    id: UUID | None = Field(description="Null for barcode products (their own serving size)")
    label: str = Field(description="Household measure: roti, katori, cup, piece")
    grams: float = Field(gt=0)
    is_default: bool
    is_draft: bool = Field(default=False, description="FORGE estimate awaiting dietitian review")


class Nutrients100g(ApiModel):
    energy_kcal: float = Field(ge=0, le=900)
    protein_g: float = Field(ge=0, le=100)
    fat_g: float = Field(ge=0, le=100)
    carbs_g: float = Field(ge=0, le=100)
    fibre_g: float | None = Field(default=None, ge=0, le=100)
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
    kind: Literal["food", "barcode_product"] = "food"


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
    label: str = Field(min_length=1, max_length=40)
    grams: float = Field(gt=0, le=5000)


class FoodCreate(ApiModel):
    name: str = Field(min_length=2, max_length=160)
    brand: str | None = Field(default=None, max_length=120)
    barcode: str | None = Field(default=None, pattern=r"^[0-9]{8,14}$")
    state: FoodState = "as_sold"
    canonical_id: UUID | None = None
    per_100g: Nutrients100g
    servings: list[ServingInput] = Field(default=[], max_length=10)
    allergen_tags: list[Allergen] = []


class FoodUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    per_100g: Nutrients100g | None = None
    servings: list[ServingInput] | None = Field(default=None, max_length=10)
    allergen_tags: list[Allergen] | None = None


class IngredientInput(ApiModel):
    food_item_id: UUID
    quantity_g: float = Field(gt=0, le=10000)


class Ingredient(IngredientInput):
    name: str
    state: FoodState


class RecipeWrite(ApiModel):
    name: str = Field(min_length=2, max_length=160)
    servings: int = Field(ge=1, le=50)
    cooked_weight_g: float | None = Field(default=None, gt=0, le=50000)
    ingredients: list[IngredientInput] = Field(min_length=1, max_length=40)


class Recipe(ApiModel):
    id: UUID
    name: str
    servings: int
    cooked_weight_g: float | None
    ingredients: list[Ingredient]
    per_serving: MacroTargets = Field(description="Computed from ingredients in code")
    per_100g_cooked: MacroTargets | None = Field(description="When the cooked weight is known")


class SavedMealWrite(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    items: list[IngredientInput] = Field(min_length=1, max_length=30)


class SavedMeal(ApiModel):
    id: UUID
    name: str
    items: list[Ingredient]
    totals: MacroTargets


class RecentFood(ApiModel):
    food: FoodSummary
    times_logged: int
    last_quantity_g: float
