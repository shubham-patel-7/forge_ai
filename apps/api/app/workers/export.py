"""Builds a user's data export.

Tables are discovered, not listed: every table with a `user_id` column is included, so a
table added in a later milestone is exported without anyone remembering to add it.
"""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.db.models  # noqa: F401  (registers every table)
from app.db.base import Base

# Secrets are never exported, even to their owner.
EXCLUDED_COLUMNS = frozenset({"password_hash", "token_hash"})
FORMAT_VERSION = 1


def owned_tables() -> list[str]:
    return sorted(name for name, table in Base.metadata.tables.items() if "user_id" in table.c)


def _rows(session: Session, table_name: str, column: str, user_id: UUID) -> list[dict[str, Any]]:
    table = Base.metadata.tables[table_name]
    columns = [c for c in table.c if c.name not in EXCLUDED_COLUMNS]
    order = [table.c.created_at] if "created_at" in table.c else []
    result = session.execute(select(*columns).where(table.c[column] == user_id).order_by(*order))
    return [dict(row._mapping) for row in result]


def _where(session: Session, table_name: str, column: str, ids: list[Any]) -> list[dict[str, Any]]:
    table = Base.metadata.tables[table_name]
    if not ids:
        return []
    result = session.execute(select(table).where(table.c[column].in_(ids)))
    return [dict(row._mapping) for row in result]


# Child tables without a user column, parent first: (table, foreign key, parent).
CHILD_TABLES = (
    ("program_versions", "program_id", "training_programs"),
    ("program_weeks", "program_version_id", "program_versions"),
    ("program_days", "program_week_id", "program_weeks"),
    ("template_slots", "program_day_id", "program_days"),
    ("program_day_exercises", "template_slot_id", "template_slots"),
    ("exercise_muscles", "exercise_id", "exercises"),
    ("exercise_patterns", "exercise_id", "exercises"),
    ("exercise_equipment", "exercise_id", "exercises"),
    ("day_type_macro_targets", "calorie_target_id", "calorie_target_history"),
    ("food_servings", "food_item_id", "food_items"),
    ("recipe_ingredients", "recipe_id", "recipes"),
    ("saved_meal_items", "saved_meal_id", "saved_meals"),
    ("diet_plan_meals", "diet_plan_id", "diet_plans"),
    ("diet_plan_items", "diet_plan_meal_id", "diet_plan_meals"),
)


def build_export(session: Session, user_id: UUID) -> dict[str, Any]:
    tables = {name: _rows(session, name, "user_id", user_id) for name in owned_tables()}
    tables["exercises"] = _rows(session, "exercises", "owner_user_id", user_id)
    tables["food_items"] = _rows(session, "food_items", "owner_user_id", user_id)
    for name, column, parent in CHILD_TABLES:
        tables[name] = _where(session, name, column, [row["id"] for row in tables[parent]])
    return {
        "format_version": FORMAT_VERSION,
        "generated_at": datetime.now(UTC),
        "notes": [
            "All quantities are metric.",
            "Screening answers are never stored; only the outcome of each screen is kept.",
            "Values with source 'estimated' or 'calculated' are not measurements.",
        ],
        "account": _rows(session, "users", "id", user_id),
        "tables": tables,
    }


def _default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    raise TypeError(f"cannot serialise {type(value).__name__}")


def to_json(document: dict[str, Any]) -> bytes:
    return json.dumps(document, default=_default, indent=2, sort_keys=True).encode("utf-8")
