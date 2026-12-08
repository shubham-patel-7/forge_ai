"""Foods, logging, recipes, saved meals and diet plans (docs/erd.md §7, ADR 0015).

Nutrients are stored per 100 g in one state only; raw and cooked are separate rows linked
by `raw_counterpart_id` and an explicit yield factor. Open Food Facts products are kept in
their own table (`barcode_products`) so the ODbL share-alike terms stay with that data.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedMixin, IdMixin, OwnedMixin, TimestampMixin, in_set

FOOD_STATES = ("raw", "cooked", "as_sold")
DIET_CLASSES = ("vegan", "vegetarian", "egg", "meat", "fish")
MEAL_SLOTS = ("breakfast", "lunch", "dinner", "snack", "pre_workout", "post_workout")
ENTRY_METHODS = ("search", "barcode", "photo_confirmed", "saved_meal", "plan", "recipe")


def _fk(target: str, *, nullable: bool = False, cascade: bool = True) -> Mapped[UUID]:
    return mapped_column(
        PG_UUID(as_uuid=True),
        # NO ACTION (checked at statement end) so deleting an account removes logs and the
        # user's own foods in one go; shared foods cannot be deleted while referenced.
        ForeignKey(target, ondelete="CASCADE" if cascade else None),
        nullable=nullable,
    )


class FoodItem(Base, IdMixin, TimestampMixin):
    __tablename__ = "food_items"

    owner_user_id: Mapped[UUID | None] = _fk("users.id", nullable=True)
    canonical_id: Mapped[UUID | None] = _fk("food_items.id", nullable=True, cascade=False)
    data_source_id: Mapped[UUID] = _fk("data_sources.id", cascade=False)
    external_id: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[str | None] = mapped_column(Text)
    barcode: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, nullable=False)
    raw_counterpart_id: Mapped[UUID | None] = _fk("food_items.id", nullable=True, cascade=False)
    yield_factor: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    yield_formula: Mapped[str | None] = mapped_column(Text)
    energy_kcal_100g: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    protein_g_100g: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    fat_g_100g: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    carbs_g_100g: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    fibre_g_100g: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    nutrients_100g: Mapped[dict[str, float]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    # Null for user foods: unknown, so the planner never uses them.
    diet_class: Mapped[str | None] = mapped_column(Text)
    allergen_tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    restriction_tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    planner_roles: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    region: Mapped[str | None] = mapped_column(Text)
    cost_level: Mapped[int] = mapped_column(Integer, nullable=False, server_default="2")
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="10")
    plan_by_serving: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    energy_mismatch_flag: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    review_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="source_data")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(in_set("state", FOOD_STATES), name="state"),
        CheckConstraint(in_set("diet_class", DIET_CLASSES), name="diet_class"),
        CheckConstraint(
            in_set("review_status", ("source_data", "user_entered", "reviewed")), name="review"
        ),
        CheckConstraint(
            "energy_kcal_100g >= 0 AND protein_g_100g >= 0 AND fat_g_100g >= 0 "
            "AND carbs_g_100g >= 0 AND protein_g_100g + fat_g_100g + carbs_g_100g <= 101",
            name="nutrients",
        ),
        CheckConstraint("yield_factor IS NULL OR yield_factor > 0", name="yield"),
        CheckConstraint("cost_level BETWEEN 1 AND 3", name="cost"),
        UniqueConstraint("data_source_id", "external_id"),
        Index("ix_food_items_barcode", "barcode"),
        Index(
            "ix_food_items_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
        Index(
            "uq_food_items_custom_name",
            "owner_user_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("owner_user_id IS NOT NULL AND deleted_at IS NULL"),
        ),
    )


class FoodServing(Base, IdMixin):
    __tablename__ = "food_servings"

    food_item_id: Mapped[UUID] = _fk("food_items.id")
    label: Mapped[str] = mapped_column(Text, nullable=False)
    grams: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_draft: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    __table_args__ = (
        UniqueConstraint("food_item_id", "label"),
        CheckConstraint("grams > 0", name="grams"),
    )


class BarcodeProduct(Base, IdMixin, TimestampMixin):
    """A product looked up on Open Food Facts (ODbL). Separate table, never merged into foods."""

    __tablename__ = "barcode_products"

    data_source_id: Mapped[UUID] = _fk("data_sources.id", cascade=False)
    barcode: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[str | None] = mapped_column(Text)
    energy_kcal_100g: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    protein_g_100g: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    fat_g_100g: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    carbs_g_100g: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    fibre_g_100g: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    serving_g: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    allergen_tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    energy_mismatch_flag: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Recipe(Base, IdMixin, TimestampMixin, OwnedMixin):
    """Nutrients are computed from the ingredients in code; there are no nutrient columns."""

    __tablename__ = "recipes"

    name: Mapped[str] = mapped_column(Text, nullable=False)
    servings: Mapped[int] = mapped_column(Integer, nullable=False)
    cooked_weight_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 1))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("servings >= 1", name="servings"),
        CheckConstraint("cooked_weight_g IS NULL OR cooked_weight_g > 0", name="cooked_weight"),
    )


class RecipeIngredient(Base, IdMixin):
    __tablename__ = "recipe_ingredients"

    recipe_id: Mapped[UUID] = _fk("recipes.id")
    food_item_id: Mapped[UUID] = _fk("food_items.id", cascade=False)
    quantity_g: Mapped[Decimal] = mapped_column(Numeric(8, 1), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (CheckConstraint("quantity_g > 0", name="quantity"),)


class SavedMeal(Base, IdMixin, TimestampMixin, OwnedMixin):
    __tablename__ = "saved_meals"

    name: Mapped[str] = mapped_column(Text, nullable=False)


class SavedMealItem(Base, IdMixin):
    __tablename__ = "saved_meal_items"

    saved_meal_id: Mapped[UUID] = _fk("saved_meals.id")
    food_item_id: Mapped[UUID] = _fk("food_items.id", cascade=False)
    quantity_g: Mapped[Decimal] = mapped_column(Numeric(8, 1), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (CheckConstraint("quantity_g > 0", name="quantity"),)


class FoodLog(Base, IdMixin, TimestampMixin, OwnedMixin):
    """Client UUID + client_op_id make retries harmless (rule 5). The nutrient snapshot
    freezes what was eaten, so later food edits never rewrite history (rule 6)."""

    __tablename__ = "food_logs"

    client_op_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    food_item_id: Mapped[UUID | None] = _fk("food_items.id", nullable=True, cascade=False)
    barcode_product_id: Mapped[UUID | None] = _fk(
        "barcode_products.id", nullable=True, cascade=False
    )
    recipe_id: Mapped[UUID | None] = _fk("recipes.id", nullable=True, cascade=False)
    serving_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("food_servings.id", ondelete="SET NULL")
    )
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    meal_slot: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    quantity_g: Mapped[Decimal] = mapped_column(Numeric(8, 1), nullable=False)
    serving_label: Mapped[str | None] = mapped_column(Text)
    serving_count: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    nutrient_snapshot: Mapped[dict[str, float]] = mapped_column(JSONB, nullable=False)
    entry_method: Mapped[str] = mapped_column(Text, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(food_item_id, barcode_product_id, recipe_id) = 1", name="one_source"
        ),
        CheckConstraint("quantity_g > 0", name="quantity"),
        CheckConstraint(in_set("meal_slot", MEAL_SLOTS), name="meal_slot"),
        CheckConstraint(in_set("entry_method", ENTRY_METHODS), name="entry_method"),
        UniqueConstraint("user_id", "client_op_id"),
        Index("ix_food_logs_user_date", "user_id", "local_date"),
    )


class DietPlan(Base, IdMixin, CreatedMixin, OwnedMixin):
    """Totals are computed from the foods; there are no nutrient columns here."""

    __tablename__ = "diet_plans"

    calorie_target_id: Mapped[UUID] = _fk("calorie_target_history.id", cascade=False)
    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    constraints: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    day_targets: Mapped[list[dict[str, float]]] = mapped_column(JSONB, nullable=False)
    generator_version: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="proposed")

    __table_args__ = (
        CheckConstraint(in_set("status", ("proposed", "active", "archived")), name="status"),
        Index(
            "uq_diet_plans_active",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )


class DietPlanMeal(Base, IdMixin):
    __tablename__ = "diet_plan_meals"

    diet_plan_id: Mapped[UUID] = _fk("diet_plans.id")
    day_index: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    meal_slot: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint("diet_plan_id", "day_index", "position"),
        CheckConstraint("day_index BETWEEN 0 AND 6", name="day_index"),
        CheckConstraint(in_set("meal_slot", MEAL_SLOTS), name="meal_slot"),
    )


class DietPlanItem(Base, IdMixin):
    __tablename__ = "diet_plan_items"

    diet_plan_meal_id: Mapped[UUID] = _fk("diet_plan_meals.id")
    food_item_id: Mapped[UUID] = _fk("food_items.id", cascade=False)
    quantity_g: Mapped[Decimal] = mapped_column(Numeric(8, 1), nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (CheckConstraint("quantity_g > 0", name="quantity"),)
