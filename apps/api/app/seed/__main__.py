"""`make seed`: load the original catalogue into the database. Safe to run repeatedly."""

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import seed
from app.db.models import (
    DataSource,
    Equipment,
    Exercise,
    ExerciseEquipment,
    ExerciseEquivalency,
    ExerciseMuscle,
    ExercisePattern,
    ExerciseRelation,
    FoodItem,
    FoodServing,
    MovementPattern,
    Muscle,
)
from app.db.session import sync_session
from app.domain import nutrients
from app.science import get_science_defaults


def _upsert(session: Session, model: Any, key: str, value: str, **fields: Any) -> Any:
    row = session.execute(select(model).where(getattr(model, key) == value)).scalar_one_or_none()
    if row is None:
        row = model(**{key: value})
        session.add(row)
    for name, field_value in fields.items():
        setattr(row, name, field_value)
    session.flush()
    return row


def _loading_type(equipment: list[str], categories: dict[str, str]) -> str:
    if not equipment:
        return "bodyweight"
    first = equipment[0].split("|")[0]
    return "external_load" if categories[first] in ("free_weight", "machine") else categories[first]


def run(session: Session) -> int:
    data = seed.catalogue()
    src = data["data_source"]
    source = _upsert(
        session,
        DataSource,
        "name",
        src["name"],
        licence=src["licence"],
        attribution_text=src["attribution_text"],
    )
    muscles = {
        slug: _upsert(session, Muscle, "slug", slug, name=name, muscle_group=group)
        for slug, (name, group) in data["muscles"].items()
    }
    patterns = {
        slug: _upsert(session, MovementPattern, "slug", slug, plane=spec["plane"])
        for slug, spec in data["patterns"].items()
    }
    equipment = {
        slug: _upsert(session, Equipment, "slug", slug, name=name, category=category)
        for slug, (name, category) in data["equipment"].items()
    }
    categories = {slug: category for slug, (_, category) in data["equipment"].items()}

    rows: dict[str, Exercise] = {}
    for order, (slug, spec) in enumerate(data["exercises"].items()):
        row = session.execute(
            select(Exercise).where(Exercise.slug == slug, Exercise.owner_user_id.is_(None))
        ).scalar_one_or_none()
        if row is None:
            row = Exercise(slug=slug)
            session.add(row)
        pattern = data["patterns"][spec["p"]]
        row.data_source_id = source.id
        row.name = spec["n"]
        row.logging_modality = spec.get("m", "load_reps")
        row.laterality = "unilateral" if spec.get("uni") else "bilateral"
        row.loading_type = _loading_type(spec.get("eq", []), categories)
        row.impact_level = "high" if spec.get("hi") else "low"
        row.skill_demand = spec.get("sk", 2)
        row.stability_demand = 4 if spec.get("uni") else 2
        row.beginner_suitable = not spec.get("adv", False)
        row.heavy_barbell = spec.get("heavy", False)
        row.preference_order = order
        row.contraindication_tags = spec.get("no", [])
        row.joint_stress_tags = spec.get("no", [])
        row.resistance_ceiling = spec.get("cap")
        row.coaching = {
            "cues": spec["cues"],
            "common_mistakes": [pattern["mistake"]],
            "setup": pattern["setup"],
            "bracing": pattern["bracing"],
        }
        # `review_status` is left alone: only a human reviewer may change it.
        rows[slug] = row
    session.flush()

    ids = [row.id for row in rows.values()]
    for link in (ExerciseMuscle, ExercisePattern, ExerciseEquipment):
        session.execute(delete(link).where(link.exercise_id.in_(ids)))
    session.execute(delete(ExerciseRelation).where(ExerciseRelation.from_exercise_id.in_(ids)))
    for slug, spec in data["exercises"].items():
        exercise_id = rows[slug].id
        for muscle, activation in seed.muscle_activations(spec).items():
            session.add(
                ExerciseMuscle(
                    exercise_id=exercise_id,
                    muscle_id=muscles[muscle].id,
                    activation=activation,
                    role="primary" if activation >= 1 else "secondary",
                )
            )
        session.add(
            ExercisePattern(
                exercise_id=exercise_id, pattern_id=patterns[spec["p"]].id, is_primary=True
            )
        )
        for group, options in enumerate(spec.get("eq", [])):
            for item in options.split("|"):
                session.add(
                    ExerciseEquipment(
                        exercise_id=exercise_id,
                        equipment_id=equipment[item].id,
                        option_group=group,
                    )
                )
        for key, relation in (("reg", "regression"), ("pro", "progression")):
            if target := spec.get(key):
                session.add(
                    ExerciseRelation(
                        from_exercise_id=exercise_id,
                        to_exercise_id=rows[target].id,
                        relation=relation,
                    )
                )
    _equivalencies(session, data, rows, source.id)
    session.commit()
    return len(rows)


def _equivalencies(
    session: Session, data: dict[str, Any], rows: dict[str, Exercise], source_id: Any
) -> None:
    """Upsert the curated pairs. A reviewer's sign-off on an existing pair is never touched."""
    for original, pairs in data.get("equivalencies", {}).items():
        for alternative, fidelity, differences in pairs:
            row = session.execute(
                select(ExerciseEquivalency).where(
                    ExerciseEquivalency.original_exercise_id == rows[original].id,
                    ExerciseEquivalency.alternative_exercise_id == rows[alternative].id,
                )
            ).scalar_one_or_none()
            if row is None:
                row = ExerciseEquivalency(
                    original_exercise_id=rows[original].id,
                    alternative_exercise_id=rows[alternative].id,
                )
                session.add(row)
            if row.reviewed_by is None:
                row.fidelity = fidelity
                row.differences = differences
                row.data_source_id = source_id


def load_foods(session: Session) -> int:
    """Upsert the USDA foods by external id. Nutrients are copied as published, never edited."""
    data = seed.foods()
    src = data["source"]
    source = _upsert(
        session,
        DataSource,
        "name",
        src["name"],
        licence=src["licence"],
        licence_url=src["licence_url"],
        attribution_text=src["attribution"],
        share_alike=src["share_alike"],
    )
    cfg = get_science_defaults()
    existing = {
        row.external_id: row
        for row in session.execute(
            select(FoodItem).where(FoodItem.data_source_id == source.id)
        ).scalars()
    }
    rows: dict[str, FoodItem] = {}
    for f in data["foods"]:
        n = f["per_100g"]
        row = existing.get(f["external_id"]) or FoodItem(
            data_source_id=source.id, external_id=f["external_id"]
        )
        row.name, row.state, row.diet_class = f["name"], f["state"], f["diet"]
        row.energy_kcal_100g, row.protein_g_100g = n["energy_kcal"], n["protein_g"]
        row.fat_g_100g, row.carbs_g_100g, row.fibre_g_100g = (
            n["fat_g"],
            n["carbs_g"],
            n.get("fibre_g"),
        )
        row.nutrients_100g = {
            k: v
            for k, v in n.items()
            if k not in ("energy_kcal", "protein_g", "fat_g", "carbs_g", "fibre_g")
        }
        row.allergen_tags, row.restriction_tags = f["allergens"], f["tags"]
        row.planner_roles, row.region = f["roles"], f["region"]
        row.cost_level, row.prep_minutes = f["cost"], f["prep_min"]
        row.plan_by_serving = f["step"] == "serving"
        row.yield_factor, row.yield_formula = f["yield_factor"], f["yield_formula"]
        row.energy_mismatch_flag = nutrients.energy_mismatch(
            nutrients.Nutrients(n["energy_kcal"], n["protein_g"], n["fat_g"], n["carbs_g"]), cfg
        )
        session.add(row)
        rows[f["external_id"]] = row
    session.flush()
    for f in data["foods"]:
        row = rows[f["external_id"]]
        raw = f["raw_external_id"]
        row.raw_counterpart_id = rows[raw].id if raw else None
        session.execute(delete(FoodServing).where(FoodServing.food_item_id == row.id))
        for s in f["servings"]:
            serving = FoodServing(food_item_id=row.id, label=s["label"], grams=s["grams"])
            serving.is_default, serving.is_draft = s.get("default", False), s.get("draft", False)
            session.add(serving)
    session.commit()
    return len(rows)


if __name__ == "__main__":
    with sync_session() as db:
        print(f"Seeded {run(db)} draft exercises.")
        print(f"Seeded {load_foods(db)} USDA foods.")
