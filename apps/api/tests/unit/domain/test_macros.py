"""Calorie and macro targets (science spec §6, §9 golden cases). Written before the engine."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain import macros as mc
from app.domain.macros import GoalInput, Person
from app.science import get_science_defaults

CFG = get_science_defaults()
MALE_80 = Person(weight_kg=80, sex="male", bmi=26.1)


def _targets(goal: GoalInput, person: Person = MALE_80, maintenance: float = 2750) -> mc.Targets:
    return mc.targets(person, goal, maintenance, CFG)


def _codes(t: mc.Targets) -> set[str]:
    return {n.code for n in t.notices}


# --- golden cases (science spec §9) ---------------------------------------------------------


def test_fat_loss_deficit_at_half_a_percent() -> None:
    t = _targets(GoalInput("fat_loss", "rate_pct", 0.5))
    assert t.macros.calories_kcal == 2750 - 440 and t.rate_pct_per_week == pytest.approx(0.5)


def test_deficit_conversion_from_kcal() -> None:
    assert mc.rate_from_kcal(300, 80, CFG) == pytest.approx(0.34, abs=0.005)
    assert mc.rate_from_kcal(500, 80, CFG) == pytest.approx(0.57, abs=0.005)
    assert mc.kcal_from_rate(0.5, 80, CFG) == pytest.approx(440)


def test_protein_for_gaining_at_1_8() -> None:
    t = _targets(GoalInput("muscle_gain"), Person(80, "male", 24, diet_type="non_vegetarian"))
    assert t.macros.protein_g == 144 and t.protein_basis == "body_weight"


def test_macro_reconcile_example() -> None:
    assert mc.carbs_for(2500, 150, 70) == 317.5


def test_unit_conversion_g_per_lb() -> None:
    assert mc.g_per_lb_to_g_per_kg(0.8) == pytest.approx(1.76, abs=0.005)
    assert mc.g_per_lb_to_g_per_kg(1.0) == pytest.approx(2.20, abs=0.005)


# --- rails -----------------------------------------------------------------------------------


def test_rate_above_the_rail_is_clamped_and_the_user_is_told() -> None:
    t = _targets(GoalInput("fat_loss", "rate_pct", 1.5))
    assert t.clamped and "rate_capped" in _codes(t)
    assert t.rate_pct_per_week <= CFG.rail("max_planned_loss_rate_pct_bw_per_week") + 1e-9


def test_deficit_never_exceeds_a_quarter_of_maintenance() -> None:
    t = _targets(GoalInput("fat_loss", "kcal_per_day", 1200), maintenance=2400)
    assert 2400 - t.macros.calories_kcal <= 0.25 * 2400 + 1e-9
    assert t.clamped and _codes(t) & {"deficit_capped", "rate_capped"}


def test_calorie_floor_raises_the_target_and_says_so() -> None:
    small = Person(52, "female", 20.5)
    t = mc.targets(small, GoalInput("fat_loss", "rate_pct", 0.75), 1450, CFG)
    assert t.macros.calories_kcal == 1200 and "calorie_floor" in _codes(t)


def test_other_sex_uses_the_higher_floor() -> None:
    t = mc.targets(Person(55, "average", 20), GoalInput("fat_loss", "rate_pct", 0.75), 1700, CFG)
    assert t.macros.calories_kcal >= 1500


def test_lean_users_stay_at_or_below_half_a_percent() -> None:
    lean = Person(75, "male", 23, body_fat_pct=10, lean_mass_kg=67.5)
    t = mc.targets(lean, GoalInput("fat_loss", "rate_pct", 0.75), 2700, CFG)
    assert t.rate_pct_per_week == pytest.approx(0.5, abs=0.005) and "lean_rate_capped" in _codes(t)


def test_kidney_flag_caps_protein() -> None:
    t = mc.targets(MALE_80, GoalInput("fat_loss"), 2750, CFG, protein_cap_g_per_kg=2.0)
    assert t.macros.protein_g <= 160


def test_surplus_is_capped() -> None:
    t = _targets(GoalInput("muscle_gain", surplus_pct=25))
    assert abs(t.macros.calories_kcal - 2750 * 1.15) <= 0.5 and "surplus_capped" in _codes(t)


# --- protein basis ---------------------------------------------------------------------------


def test_high_bmi_uses_goal_weight_then_lean_mass() -> None:
    heavy = Person(120, "male", 36)
    by_goal = mc.targets(heavy, GoalInput("fat_loss", goal_weight_kg=95), 3300, CFG)
    assert by_goal.protein_basis == "goal_weight" and by_goal.macros.protein_g == round(95 * 2.2)
    lean = Person(120, "male", 36, body_fat_pct=35, lean_mass_kg=78)
    by_lean = mc.targets(lean, GoalInput("fat_loss"), 3300, CFG)
    assert by_lean.protein_basis == "lean_mass" and by_lean.macros.protein_g == round(78 * 2.2)


def test_plant_based_diets_aim_higher_outside_a_deficit() -> None:
    vegan = Person(70, "female", 23, diet_type="vegan")
    assert mc.targets(vegan, GoalInput("maintenance"), 2200, CFG).macros.protein_g == 140


# --- arithmetic invariant (property test, science spec §6.2) --------------------------------


@settings(max_examples=3000, deadline=None)
@given(
    weight=st.floats(40, 200),
    height_m=st.floats(1.45, 2.05),
    maintenance=st.floats(1300, 4500),
    sex=st.sampled_from(["male", "female", "average"]),
    diet=st.sampled_from(["vegan", "vegetarian", "eggetarian", "non_vegetarian"]),
    goal=st.sampled_from(
        ["fat_loss", "maintenance", "muscle_gain", "recomposition", "athletic_performance"]
    ),
    rate=st.one_of(st.none(), st.floats(0, 2)),
    lean=st.one_of(st.none(), st.floats(0.55, 0.92)),
    kidney=st.booleans(),
)
def test_macros_always_reconcile_and_respect_the_rails(
    weight: float, height_m: float, maintenance: float, sex: mc.Sex, diet: str, goal: str,
    rate: float | None, lean: float | None, kidney: bool,
) -> None:  # fmt: skip
    bmi = weight / height_m**2
    person = Person(
        weight, sex, bmi, diet_type=diet,
        body_fat_pct=None if lean is None else 100 * (1 - lean),
        lean_mass_kg=None if lean is None else weight * lean,
    )  # fmt: skip
    cap = CFG.rail("max_protein_g_per_kg_kidney_flag") if kidney else None
    t = mc.targets(person, GoalInput(goal, "rate_pct" if rate is not None else None, rate),  # type: ignore[arg-type]
                   maintenance, CFG, protein_cap_g_per_kg=cap)  # fmt: skip
    m = t.macros
    assert m.protein_g >= 0 and m.fat_g >= 0 and m.carbs_g >= 0
    energy = 4 * m.protein_g + 4 * m.carbs_g + 9 * m.fat_g
    assert abs(energy - m.calories_kcal) <= max(5, 0.02 * m.calories_kcal)
    floor = mc.calorie_floor(sex, CFG)
    assert m.calories_kcal >= floor - 1e-9
    if goal == "fat_loss" and maintenance >= floor:
        assert maintenance - m.calories_kcal <= 0.25 * maintenance + 1
        assert t.rate_pct_per_week <= CFG.rail("max_planned_loss_rate_pct_bw_per_week") + 1e-6
    assert m.protein_g <= CFG.nut("protein_max_g_per_kg") * weight + 0.5
    if cap is not None:
        assert m.protein_g <= cap * weight + 0.5


# --- day types (science spec §6.1a, golden) -------------------------------------------------

WEEKS = [
    ["heavy", "rest", "moderate", "rest", "heavy", "easy", "rest"],
    ["heavy", "rest", "rest", "rest", "rest", "rest", "rest"],
    ["heavy", "heavy", "heavy", "heavy", "heavy", "heavy", "rest"],
    ["rest"] * 7,
    ["play", "easy", "heavy", "moderate", "rest", "heavy", "easy"],
]


@pytest.mark.parametrize("week", WEEKS)
def test_day_types_average_to_the_weekly_target(week: list[mc.DayType]) -> None:
    base = _targets(GoalInput("fat_loss", "rate_pct", 0.5)).macros
    split = mc.day_type_split(base, week, CFG)
    days = [split[d] for d in week]
    average = sum(d.calories_kcal for d in days) / 7
    assert abs(average - base.calories_kcal) <= 0.01 * base.calories_kcal
    assert {d.protein_g for d in days} == {base.protein_g}
    assert {d.fat_g for d in days} == {base.fat_g}
    for d in days:
        assert abs(d.calories_kcal - base.calories_kcal) <= 0.1 * base.calories_kcal + 1
        assert abs(d.carbs_g - base.carbs_g) <= 0.2 * base.carbs_g + 0.5
        assert abs(4 * (d.protein_g + d.carbs_g) + 9 * d.fat_g - d.calories_kcal) <= 5
    if "heavy" in week and "rest" in week:
        assert split["heavy"].carbs_g > split["rest"].carbs_g


def test_habit_targets_follow_the_goal() -> None:
    assert mc.habit_targets("fat_loss", CFG) == {"steps": (8000, 10000), "sleep_hours": (7, 9)}
    assert mc.habit_targets("muscle_gain", CFG)["steps"] == (7000, 10000)


def test_day_types_default_on_for_athletes_and_frequent_trainers() -> None:
    assert mc.day_types_default("athletic_performance", 2, CFG)
    assert mc.day_types_default("fat_loss", 4, CFG)
    assert not mc.day_types_default("fat_loss", 3, CFG)
    assert not mc.day_types_default("maintenance", 6, CFG)
