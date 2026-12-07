"""Calorie, macro, day-type and habit targets (science spec §2.2, §6.1, §6.1a, §6.2).

Pure and deterministic. The caller supplies maintenance (formula or approved observed
estimate) and decides, from the screening flags, whether targets may be set at all.
Every limit comes from `science_defaults.yaml`; the rails can only make a target safer.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from app.domain.science_config import ScienceDefaults

Sex = Literal["male", "female", "average"]
GoalType = Literal[
    "fat_loss", "maintenance", "muscle_gain", "recomposition", "athletic_performance", "mobility"
]
DayType = Literal["heavy", "moderate", "easy", "play", "rest"]
ProteinBasis = Literal["body_weight", "lean_mass", "goal_weight"]

FORMULA = ("forge_macros", "1")
PLANT_DIETS = ("vegan", "vegetarian", "eggetarian")
KCAL_PER_G = {"protein": 4, "carbs": 4, "fat": 9}
G_PER_LB_TO_G_PER_KG = 2.20462


@dataclass(frozen=True, slots=True)
class Person:
    weight_kg: float
    sex: Sex
    bmi: float | None
    diet_type: str | None = None
    # Only measured or user-entered body composition; an estimate never sets protein.
    body_fat_pct: float | None = None
    lean_mass_kg: float | None = None
    experience: str = "intermediate"


@dataclass(frozen=True, slots=True)
class GoalInput:
    goal_type: GoalType
    deficit_kind: Literal["rate_pct", "kcal_per_day"] | None = None
    deficit_value: float | None = None
    surplus_pct: float | None = None
    goal_weight_kg: float | None = None


@dataclass(frozen=True, slots=True)
class Macros:
    calories_kcal: float
    protein_g: float
    fat_g: float
    carbs_g: float
    fibre_g: float


@dataclass(frozen=True, slots=True)
class Notice:
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class Targets:
    macros: Macros
    maintenance_kcal: float
    rate_pct_per_week: float
    protein_basis: ProteinBasis
    clamped: bool
    notices: tuple[Notice, ...]


def rate_from_kcal(kcal_per_day: float, weight_kg: float, cfg: ScienceDefaults) -> float:
    """Daily deficit to % body weight per week: kcal x 7 / 7700 / weight (science spec §6.1a)."""
    return kcal_per_day * 7 / cfg.nut("kcal_per_kg_body_mass") / weight_kg * 100


def kcal_from_rate(rate_pct: float, weight_kg: float, cfg: ScienceDefaults) -> float:
    return rate_pct / 100 * weight_kg * cfg.nut("kcal_per_kg_body_mass") / 7


def g_per_lb_to_g_per_kg(g_per_lb: float) -> float:
    return g_per_lb * G_PER_LB_TO_G_PER_KG


def carbs_for(calories_kcal: float, protein_g: float, fat_g: float) -> float:
    """Carbohydrate is the remainder after protein and fat (4 / 4 / 9 kcal per g)."""
    return (calories_kcal - 4 * protein_g - 9 * fat_g) / 4


def calorie_floor(sex: Sex, cfg: ScienceDefaults) -> float:
    male = cfg.rail("min_daily_calories_male_kcal")
    female = cfg.rail("min_daily_calories_female_kcal")
    return female if sex == "female" else male  # "other" uses the higher floor


def _is_lean(person: Person, cfg: ScienceDefaults) -> bool:
    if person.body_fat_pct is None:
        return False
    male, female = cfg.nut("lean_body_fat_male_pct"), cfg.nut("lean_body_fat_female_pct")
    limit = {"male": male, "female": female, "average": (male + female) / 2}[person.sex]
    return person.body_fat_pct < limit


def _calories(
    person: Person, goal: GoalInput, maintenance: float, cfg: ScienceDefaults
) -> tuple[float, bool, list[Notice]]:
    notices: list[Notice] = []
    clamped = False
    kcal = maintenance
    if goal.goal_type == "fat_loss":
        if goal.deficit_kind == "kcal_per_day" and goal.deficit_value is not None:
            rate = rate_from_kcal(goal.deficit_value, person.weight_kg, cfg)
        elif goal.deficit_kind == "rate_pct" and goal.deficit_value is not None:
            rate = goal.deficit_value
        else:
            rate = cfg.nut("fat_loss_rate_default_pct")
        lean_max = cfg.nut("lean_max_rate_pct")
        if _is_lean(person, cfg) and rate > lean_max:
            rate = lean_max
            notices.append(Notice("lean_rate_capped", f"Lean users lose at most {lean_max:g}% "
                                  "of body weight a week, to protect muscle."))  # fmt: skip
        rail = cfg.rail("max_planned_loss_rate_pct_bw_per_week")
        if rate > rail:
            rate, clamped = rail, True
            notices.append(Notice("rate_capped", f"The planned loss rate was lowered to {rail:g}% "
                                  "of body weight a week, the safe maximum."))  # fmt: skip
        deficit = kcal_from_rate(rate, person.weight_kg, cfg)
        max_pct = cfg.rail("max_deficit_pct_of_maintenance")
        if deficit > max_pct / 100 * maintenance:
            deficit, clamped = max_pct / 100 * maintenance, True
            notices.append(Notice("deficit_capped", f"The deficit was limited to {max_pct:g}% "
                                  "below maintenance."))  # fmt: skip
        kcal = maintenance - deficit
    elif goal.goal_type == "muscle_gain":
        default = {"beginner": "surplus_beginner_pct", "advanced": "surplus_advanced_pct"}.get(
            person.experience, "surplus_intermediate_pct"
        )
        surplus = goal.surplus_pct if goal.surplus_pct is not None else cfg.nut(default)
        cap = cfg.nut("surplus_max_pct")
        if surplus > cap:
            surplus = cap
            notices.append(Notice("surplus_capped", f"The surplus was limited to {cap:g}% above "
                                  "maintenance; more mostly adds fat."))  # fmt: skip
        kcal = maintenance * (1 + surplus / 100)
    elif goal.goal_type == "athletic_performance":
        kcal = maintenance * (1 + cfg.nut("performance_surplus_pct") / 100)

    floor = calorie_floor(person.sex, cfg)
    if kcal < floor:
        kcal, clamped = floor, True
        notices.append(Notice("calorie_floor", f"The target was raised to {floor:.0f} kcal, "
                              "the minimum FORGE will suggest."))  # fmt: skip
    # Round towards the safe side: never a deeper deficit than the rails allow.
    return (
        float(math.ceil(kcal - 1e-9) if goal.goal_type == "fat_loss" else round(kcal)),
        clamped,
        notices,
    )


def _protein(
    person: Person, goal: GoalInput, cfg: ScienceDefaults, cap_g_per_kg: float | None
) -> tuple[float, ProteinBasis]:
    if goal.goal_type == "fat_loss":
        per_kg = cfg.nut("protein_deficit_g_per_kg")
    elif person.diet_type in PLANT_DIETS:
        per_kg = cfg.nut("protein_plant_g_per_kg")
    else:
        per_kg = cfg.nut("protein_g_per_kg")
    basis: ProteinBasis = "body_weight"
    grams = per_kg * person.weight_kg
    if person.bmi is not None and person.bmi >= cfg.nut("protein_high_bmi_from"):
        if goal.goal_weight_kg is not None:
            basis, grams = "goal_weight", per_kg * goal.goal_weight_kg
        elif person.lean_mass_kg is not None:
            basis, grams = "lean_mass", cfg.nut("protein_lean_mass_g_per_kg") * person.lean_mass_kg
    grams = min(grams, cfg.nut("protein_max_g_per_kg") * person.weight_kg)
    if cap_g_per_kg is not None:
        grams = min(grams, cap_g_per_kg * person.weight_kg)
    return float(round(grams)), basis


def targets(
    person: Person,
    goal: GoalInput,
    maintenance_kcal: float,
    cfg: ScienceDefaults,
    *,
    protein_cap_g_per_kg: float | None = None,
) -> Targets:
    kcal, clamped, notices = _calories(person, goal, maintenance_kcal, cfg)
    protein, basis = _protein(person, goal, cfg, protein_cap_g_per_kg)
    fat_floor = float(round(cfg.nut("fat_floor_g_per_kg") * person.weight_kg))
    fat = max(fat_floor, float(round(cfg.nut("fat_energy_pct") / 100 * kcal / 9)))
    if carbs_for(kcal, protein, fat) < 0:
        fat = fat_floor
    if carbs_for(kcal, protein, fat) < 0:
        protein = float(max(0, (kcal - 9 * fat) // 4))
        notices.append(Notice("protein_lowered", "Protein was lowered to fit the calorie target "
                              "with the minimum fat."))  # fmt: skip
    rate = 0.0
    if goal.goal_type == "fat_loss":
        rate = max(0.0, rate_from_kcal(maintenance_kcal - kcal, person.weight_kg, cfg))
    macros = Macros(
        calories_kcal=kcal,
        protein_g=protein,
        fat_g=fat,
        carbs_g=round(max(0.0, carbs_for(kcal, protein, fat)), 1),
        fibre_g=round(cfg.nut("fibre_g_per_1000_kcal") * kcal / 1000, 1),
    )
    return Targets(macros, maintenance_kcal, rate, basis, clamped, tuple(notices))


def day_type_split(
    base: Macros, week: Sequence[DayType], cfg: ScienceDefaults
) -> dict[DayType, Macros]:
    """Carbohydrate (and so calories) up on hard days, down on rest days; protein and fat fixed.

    Shifts are centred on the week's own mix, so the seven-day average equals the base
    target, then scaled down together if any day would move more than the configured caps.
    """
    shifts = {t: cfg.nut(f"day_carb_shift_{t}") for t in set(week)}
    mean = sum(shifts[t] for t in week) / len(week)
    deltas = {t: s - mean for t, s in shifts.items()}
    largest = max(abs(d) for d in deltas.values())
    scale = 0.0
    if largest > 0 and base.carbs_g > 0:
        scale = min(
            1.0,
            cfg.nut("day_carb_shift_max_pct") / 100 / largest,
            cfg.nut("day_kcal_shift_max_pct") / 100 * base.calories_kcal
            / (4 * base.carbs_g * largest),
        )  # fmt: skip
    out: dict[DayType, Macros] = {}
    for t, d in deltas.items():
        kcal = float(round(base.calories_kcal + 4 * base.carbs_g * scale * d))
        out[t] = replace(
            base,
            calories_kcal=kcal,
            carbs_g=round(carbs_for(kcal, base.protein_g, base.fat_g), 1),
            fibre_g=round(cfg.nut("fibre_g_per_1000_kcal") * kcal / 1000, 1),
        )
    return out


def day_types_default(goal_type: GoalType, training_days: int | None, cfg: ScienceDefaults) -> bool:
    """On by default for performance goals and for fat loss with frequent training (§6.1a)."""
    if goal_type == "athletic_performance":
        return True
    return goal_type == "fat_loss" and (training_days or 0) >= cfg.nut(
        "day_types_min_training_days"
    )


def habit_targets(goal_type: GoalType, cfg: ScienceDefaults) -> dict[str, tuple[float, float]]:
    steps = cfg.nut_range("steps_fat_loss" if goal_type == "fat_loss" else "steps_default")
    return {"steps": steps, "sleep_hours": cfg.nut_range("sleep_hours")}
