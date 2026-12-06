"""BMR and TDEE (science spec §3). Goal calorie targets are added in M6.

Both are prediction equations, so every result is an estimate and is labelled as one.
The activity multiplier already includes planned training: logged workouts are never
added on top (ADR 0005).
"""

import math
from typing import Literal, get_args

from app.domain.labelled import Source
from app.domain.science_config import ScienceDefaults

SexConstant = Literal["male", "female", "average"]
ActivityLevel = Literal["sedentary", "light", "moderate", "high", "very_high"]
BmrEquation = Literal["mifflin_st_jeor", "katch_mcardle"]

ACTIVITY_LEVELS: tuple[ActivityLevel, ...] = get_args(ActivityLevel)

MIFFLIN_FORMULA = ("mifflin_st_jeor", "1990.1")
KATCH_FORMULA = ("katch_mcardle", "1")
TDEE_FORMULA = ("bmr_x_activity_multiplier", "1")


def _positive(name: str, value: float) -> None:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive number")


def mifflin_st_jeor(
    weight_kg: float,
    height_cm: float,
    age_years: int,
    constant: SexConstant,
    cfg: ScienceDefaults,
) -> float:
    """Mifflin-St Jeor. `constant` picks the sex term; "average" is the midpoint of the two."""
    _positive("weight_kg", weight_kg)
    _positive("height_cm", height_cm)
    if age_years < 0:
        raise ValueError("age_years must not be negative")

    male = cfg.assessment_number("mifflin_constant_male")
    female = cfg.assessment_number("mifflin_constant_female")
    term = {"male": male, "female": female, "average": (male + female) / 2}[constant]
    return (
        cfg.assessment_number("mifflin_weight_coefficient") * weight_kg
        + cfg.assessment_number("mifflin_height_coefficient") * height_cm
        - cfg.assessment_number("mifflin_age_coefficient") * age_years
        + term
    )


def katch_mcardle_allowed(body_fat_source: Source | None) -> bool:
    """Katch-McArdle needs real lean mass: measured or user-entered body fat, never an estimate."""
    return body_fat_source in ("measured", "user_entered")


def katch_mcardle(lean_mass_kg: float, cfg: ScienceDefaults) -> float:
    _positive("lean_mass_kg", lean_mass_kg)
    return (
        cfg.assessment_number("katch_mcardle_constant")
        + cfg.assessment_number("katch_mcardle_lean_mass_coefficient") * lean_mass_kg
    )


def activity_multiplier(level: ActivityLevel, cfg: ScienceDefaults) -> float:
    return cfg.assessment_number(f"activity_multiplier_{level}")


def tdee(bmr_kcal: float, level: ActivityLevel, cfg: ScienceDefaults) -> float:
    _positive("bmr_kcal", bmr_kcal)
    return bmr_kcal * activity_multiplier(level, cfg)
