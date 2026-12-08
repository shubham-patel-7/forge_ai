"""Nutrient arithmetic and the diet planner (science spec §6.2, §6.5; build plan M7 exit)."""

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain import diet, macros
from app.domain import nutrients as nu
from app.domain.diet import Portion, Request
from app.domain.macros import GoalInput, Person
from app.domain.nutrients import Nutrients
from app.science import get_science_defaults

CFG = get_science_defaults()
SEED = json.loads((Path(__file__).parents[3] / "app/seed/foods_usda.json").read_text())
BY_EXT = {f["external_id"]: f for f in SEED["foods"]}
FOODS = [diet.food_from_record(f, f["external_id"], f["raw_external_id"]) for f in SEED["foods"]]
FOOD = {f.id: f for f in FOODS}
PORTIONS = {k: Portion(v["min"], v["max"], v["step"]) for k, v in SEED["roles"].items()}
LENTILS_COOKED = Nutrients(116, 9.02, 0.38, 20.13, 7.9)
LENTILS_RAW = Nutrients(352, 24.63, 1.06, 63.35, 10.7)
OIL = Nutrients(884, 0, 100, 0, 0)


# --- arithmetic matches hand calculation ----------------------------------------------------


def test_grams_scale_from_per_100g() -> None:
    n = nu.for_grams(LENTILS_COOKED, 150)
    assert (n.energy_kcal, n.protein_g, n.fat_g, n.carbs_g) == pytest.approx(
        (174, 13.53, 0.57, 30.195)
    )


def test_recipe_per_serving_and_per_100g_cooked() -> None:
    # 100 g raw lentils + 10 g oil, cooked to 350 g, 2 servings: 352 + 88.4 = 440.4 kcal.
    per_serving, per_100 = nu.recipe(
        [(LENTILS_RAW, 100), (OIL, 10)], servings=2, cooked_weight_g=350
    )
    assert per_serving.energy_kcal == pytest.approx(220.2) and per_serving.fat_g == pytest.approx(
        5.53
    )
    assert per_100 is not None and per_100.energy_kcal == pytest.approx(440.4 / 3.5)


def test_raw_and_cooked_are_never_the_same_food() -> None:
    raw, cooked = nu.for_grams(LENTILS_RAW, 100), nu.for_grams(LENTILS_COOKED, 100)
    assert raw.energy_kcal > 3 * cooked.energy_kcal
    # The only conversion is explicit and needs a yield factor.
    assert nu.raw_grams_for_cooked(273, 2.73) == pytest.approx(100)
    with pytest.raises(ValueError):
        nu.raw_grams_for_cooked(100, 0)


def test_every_cooked_food_with_a_raw_counterpart_is_a_different_record() -> None:
    for f in SEED["foods"]:
        if f["raw_external_id"]:
            raw = BY_EXT[f["raw_external_id"]]
            assert raw["state"] == "raw" and f["state"] == "cooked"
            assert raw["per_100g"] != f["per_100g"]


def test_energy_mismatch_is_flagged_not_corrected() -> None:
    odd = Nutrients(500, 10, 5, 20)  # Atwater says 165
    assert nu.energy_mismatch(odd, CFG) and odd.energy_kcal == 500
    assert not nu.energy_mismatch(LENTILS_COOKED, CFG)


def test_seed_foods_have_usda_energy_close_to_atwater() -> None:
    flagged = [f.name for f in FOODS if nu.energy_mismatch(f.per_100g, CFG)]
    assert len(flagged) <= 5, flagged  # USDA uses specific factors; a few may differ a lot


# --- planner: hard filters (property test) --------------------------------------------------


def _targets(kcal_goal: str = "maintenance", weight: float = 72, diet_type: str = "non_vegetarian",
             maintenance: float = 2400) -> list[macros.Macros]:  # fmt: skip
    t = macros.targets(Person(weight, "male", 23.5, diet_type=diet_type),
                       GoalInput(kcal_goal), maintenance, CFG)  # type: ignore[arg-type]  # fmt: skip
    return [t.macros] * 7


@settings(max_examples=60, deadline=None)
@given(
    diet_type=st.sampled_from(["vegan", "vegetarian", "eggetarian", "non_vegetarian"]),
    allergens=st.frozensets(st.sampled_from(diet.ALLERGENS), max_size=4),
    restrictions=st.frozensets(
        st.sampled_from(["no_beef", "no_pork", "halal", "jain"]), max_size=2
    ),
    meals=st.integers(2, 6),
    seed=st.integers(0, 1000),
)
def test_allergens_and_restrictions_never_appear(
    diet_type: diet.DietType,
    allergens: frozenset[str],
    restrictions: frozenset[str],
    meals: int,
    seed: int,
) -> None:
    req = Request(diet_type, allergens, restrictions, meals_per_day=meals, seed=seed)
    plan = diet.generate(FOODS, PORTIONS, req, _targets(diet_type=diet_type), CFG)
    for day in plan.days:
        for meal in day.meals:
            for item in meal.items:
                f = item.food
                assert not (f.allergens & allergens), (f.name, allergens)
                assert f.diet in diet.DIET_CLASSES[diet_type]
                if "jain" in restrictions:
                    assert not f.tags & {"root", "honey"} and f.diet not in ("meat", "fish", "egg")
                if restrictions & {"no_pork", "halal"}:
                    assert "pork" not in f.tags
                if "no_beef" in restrictions:
                    assert "beef" not in f.tags


def test_dislikes_are_hard_filters_too() -> None:
    lentils = "172421"
    plan = diet.generate(
        FOODS, PORTIONS, Request("vegan", dislikes=frozenset({lentils})), _targets(), CFG
    )
    assert all(i.food.id != lentils for d in plan.days for m in d.meals for i in m.items)


# --- planner: targets, variety, realism -----------------------------------------------------


@pytest.mark.parametrize(
    ("diet_type", "meals", "goal", "weight"),
    [
        ("non_vegetarian", 3, "maintenance", 72),
        ("non_vegetarian", 4, "fat_loss", 85),
        ("eggetarian", 4, "muscle_gain", 70),
        ("vegetarian", 4, "maintenance", 65),
        ("vegetarian", 5, "fat_loss", 75),
        ("vegan", 5, "maintenance", 68),
    ],
)
def test_plan_days_land_within_tolerance(
    diet_type: str, meals: int, goal: str, weight: float
) -> None:
    maintenance = weight * 33
    targets = _targets(goal, weight, diet_type, maintenance)
    plan = diet.generate(FOODS, PORTIONS, Request(diet_type, meals_per_day=meals), targets, CFG)  # type: ignore[arg-type]
    misses = [(d.index, d.totals.rounded(), d.target) for d in plan.days if not d.within_tolerance]
    assert plan.within_tolerance, misses


def test_no_main_dish_more_than_three_times_a_week() -> None:
    plan = diet.generate(FOODS, PORTIONS, Request("vegetarian", meals_per_day=3), _targets(), CFG)
    counts: dict[str, int] = {}
    for d in plan.days:
        for m in d.meals:
            for i in m.items:
                if i.role == "main":
                    counts[i.food.id] = counts.get(i.food.id, 0) + 1
    assert counts and max(counts.values()) <= 3


def test_fruit_and_vegetables_reach_the_daily_floor() -> None:
    plan = diet.generate(
        FOODS, PORTIONS, Request("non_vegetarian", meals_per_day=3), _targets(), CFG
    )
    for d in plan.days:
        fv = sum(i.grams for m in d.meals for i in m.items if i.role in ("fruit", "veg"))
        assert fv >= 400


def test_countable_foods_are_planned_in_whole_pieces() -> None:
    plan = diet.generate(FOODS, PORTIONS, Request("eggetarian", meals_per_day=3), _targets(), CFG)
    pieces = [i for d in plan.days for m in d.meals for i in m.items if i.food.plan_by_serving]
    assert pieces and all(i.grams % (i.food.serving_g or 1) == 0 for i in pieces)


def test_same_inputs_give_the_same_plan() -> None:
    req = Request("vegetarian", meals_per_day=4, seed=42)
    assert diet.generate(FOODS, PORTIONS, req, _targets(), CFG) == diet.generate(
        FOODS, PORTIONS, req, _targets(), CFG
    )


def test_preferences_rank_but_do_not_filter() -> None:
    cheap = diet.generate(
        FOODS, PORTIONS, Request("non_vegetarian", budget="low", region="india"), _targets(), CFG
    )
    mains = {i.food for d in cheap.days for m in d.meals for i in m.items if i.role == "main"}
    assert all(f.cost == 1 for f in mains)


def test_shopping_list_buys_raw_for_cooked_foods() -> None:
    plan = diet.generate(FOODS, PORTIONS, Request("vegan", meals_per_day=3), _targets(), CFG)
    items = dict((f.id, g) for f, g in diet.shopping_list(plan, FOOD))
    cooked_eaten = {i.food.id for d in plan.days for m in d.meals for i in m.items
                    if i.food.raw_id and i.food.yield_factor}  # fmt: skip
    assert cooked_eaten
    for cid in cooked_eaten:
        assert cid not in items and FOOD[cid].raw_id in items
        assert FOOD[FOOD[cid].raw_id or ""].state == "raw"
