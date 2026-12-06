"""Body metrics (science spec §3). Pure functions; every number comes from config.

BMI is informational only: it never feeds a target, and it is always shown with the caveat
that it cannot tell muscle from fat.
"""

import math
from datetime import date
from typing import Literal

from app.domain.science_config import ScienceDefaults

BmiCategory = Literal["underweight", "healthy", "overweight", "obese"]
CutoffSet = Literal["who", "asian", "india"]
WhtrBand = Literal["below_threshold", "at_or_above_threshold"]
NavySex = Literal["male", "female"]

BMI_FORMULA = ("bmi", "1")
WHTR_FORMULA = ("waist_to_height_ratio", "1")
NAVY_FORMULA = ("us_navy_circumference", "1")
COMPOSITION_FORMULA = ("mass_from_body_fat_pct", "1")


class InvalidMeasurementError(ValueError):
    """Inputs that cannot produce a believable result. Never guess around them."""


def _positive(name: str, value: float) -> None:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive number")


def bmi(weight_kg: float, height_cm: float) -> float:
    _positive("weight_kg", weight_kg)
    _positive("height_cm", height_cm)
    height_m = height_cm / 100
    return weight_kg / (height_m * height_m)


def bmi_category(value: float, cutoff_set: CutoffSet, cfg: ScienceDefaults) -> BmiCategory:
    if value < cfg.assessment_number("bmi_underweight_below"):
        return "underweight"
    if value >= cfg.assessment_number(f"bmi_{cutoff_set}_obese_from"):
        return "obese"
    if value >= cfg.assessment_number(f"bmi_{cutoff_set}_overweight_from"):
        return "overweight"
    return "healthy"


def waist_to_height_ratio(waist_cm: float, height_cm: float) -> float:
    _positive("waist_cm", waist_cm)
    _positive("height_cm", height_cm)
    return waist_cm / height_cm


def whtr_band(ratio: float, cfg: ScienceDefaults) -> WhtrBand:
    if ratio >= cfg.assessment_number("whtr_increased_risk_from"):
        return "at_or_above_threshold"
    return "below_threshold"


def navy_body_fat_pct(
    sex: NavySex,
    *,
    height_cm: float,
    waist_cm: float,
    neck_cm: float,
    hip_cm: float | None,
    cfg: ScienceDefaults,
) -> float:
    """US Navy circumference estimate, metric form. An estimate, never a measurement."""
    _positive("height_cm", height_cm)
    _positive("waist_cm", waist_cm)
    _positive("neck_cm", neck_cm)
    if sex == "female":
        if hip_cm is None:
            raise InvalidMeasurementError("hip_cm is needed for the female form of the estimate")
        _positive("hip_cm", hip_cm)
        girth = waist_cm + hip_cm - neck_cm
    else:
        girth = waist_cm - neck_cm
    if girth <= 0:
        raise InvalidMeasurementError("waist must be larger than neck")

    scale, a, b, c, offset = cfg.assessment_numbers(f"navy_{sex}_coefficients")
    denominator = a - b * math.log10(girth) + c * math.log10(height_cm)
    if denominator <= 0:
        raise InvalidMeasurementError("measurements do not give a plausible body-fat estimate")
    value = scale / denominator - offset

    low = cfg.assessment_number("body_fat_plausible_min_pct")
    high = cfg.assessment_number("body_fat_plausible_max_pct")
    if not low <= value <= high:
        raise InvalidMeasurementError("measurements do not give a plausible body-fat estimate")
    return value


def _check_body_fat(body_fat_pct: float) -> None:
    if not math.isfinite(body_fat_pct) or not 0 < body_fat_pct < 100:
        raise ValueError("body_fat_pct must be between 0 and 100")


def fat_mass_kg(weight_kg: float, body_fat_pct: float) -> float:
    _positive("weight_kg", weight_kg)
    _check_body_fat(body_fat_pct)
    return weight_kg * body_fat_pct / 100


def lean_mass_kg(weight_kg: float, body_fat_pct: float) -> float:
    return weight_kg - fat_mass_kg(weight_kg, body_fat_pct)


def age_in_years(date_of_birth: date, on: date) -> int:
    """Completed years. A 29 February birthday is reached on 1 March in non-leap years."""
    if date_of_birth > on:
        raise ValueError("date_of_birth is in the future")
    before_birthday = (on.month, on.day) < (date_of_birth.month, date_of_birth.day)
    return on.year - date_of_birth.year - (1 if before_birthday else 0)
