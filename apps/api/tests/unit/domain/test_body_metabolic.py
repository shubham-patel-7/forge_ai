from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain import body, metabolic
from app.science import get_science_defaults

CFG = get_science_defaults()

weights = st.floats(min_value=30, max_value=300)
heights = st.floats(min_value=120, max_value=230)
ages = st.integers(min_value=18, max_value=100)


# --- BMI -------------------------------------------------------------------------------


def test_bmi_is_kg_over_metres_squared() -> None:
    assert body.bmi(70, 175) == pytest.approx(22.857, abs=0.001)


@pytest.mark.parametrize(("weight", "height"), [(0, 170), (-1, 170), (70, 0), (70, -5)])
def test_bmi_rejects_non_positive_inputs(weight: float, height: float) -> None:
    with pytest.raises(ValueError):
        body.bmi(weight, height)


@pytest.mark.parametrize(
    ("value", "cutoffs", "expected"),
    [
        (18.49, "who", "underweight"),
        (18.5, "who", "healthy"),
        (24.99, "who", "healthy"),
        (25.0, "who", "overweight"),
        (29.99, "who", "overweight"),
        (30.0, "who", "obese"),
        (22.99, "asian", "healthy"),
        (23.0, "asian", "overweight"),
        (27.49, "asian", "overweight"),
        (27.5, "asian", "obese"),
        (23.0, "india", "overweight"),
        (24.99, "india", "overweight"),
        (25.0, "india", "obese"),
        (18.4, "india", "underweight"),
    ],
)
def test_bmi_categories_per_cutoff_set(value: float, cutoffs: str, expected: str) -> None:
    assert body.bmi_category(value, cutoffs, CFG) == expected  # type: ignore[arg-type]


@given(weights, weights, heights)
def test_bmi_rises_with_weight(w1: float, w2: float, h: float) -> None:
    lo, hi = sorted((w1, w2))
    assert body.bmi(lo, h) <= body.bmi(hi, h)


# --- Waist to height -------------------------------------------------------------------


def test_waist_to_height_ratio_and_band() -> None:
    assert body.waist_to_height_ratio(85, 175) == pytest.approx(0.4857, abs=0.0001)
    assert body.whtr_band(0.499, CFG) == "below_threshold"
    assert body.whtr_band(0.5, CFG) == "at_or_above_threshold"


def test_waist_to_height_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        body.waist_to_height_ratio(0, 175)


# --- Navy body fat ---------------------------------------------------------------------


def test_navy_female_reference() -> None:
    # 495 / (1.29579 - 0.35004*log10(70+95-32) + 0.22100*log10(165)) - 450
    # log10(133) = 2.12385, log10(165) = 2.21748 -> denominator 1.04241 -> 24.86
    value = body.navy_body_fat_pct(
        "female", height_cm=165, waist_cm=70, neck_cm=32, hip_cm=95, cfg=CFG
    )
    assert value == pytest.approx(24.86, abs=0.05)


def test_navy_female_needs_hip() -> None:
    with pytest.raises(body.InvalidMeasurementError, match="hip"):
        body.navy_body_fat_pct(
            "female", height_cm=165, waist_cm=70, neck_cm=32, hip_cm=None, cfg=CFG
        )


def test_navy_rejects_neck_not_smaller_than_waist() -> None:
    with pytest.raises(body.InvalidMeasurementError):
        body.navy_body_fat_pct("male", height_cm=175, waist_cm=38, neck_cm=38, hip_cm=None, cfg=CFG)


def test_navy_rejects_implausible_results() -> None:
    # A tape error (waist barely above neck) gives a negative percentage: refuse, never show.
    with pytest.raises(body.InvalidMeasurementError, match="plausible"):
        body.navy_body_fat_pct("male", height_cm=175, waist_cm=45, neck_cm=44, hip_cm=None, cfg=CFG)


@given(
    st.floats(min_value=70, max_value=130),
    st.floats(min_value=70, max_value=130),
)
def test_navy_male_rises_with_waist(w1: float, w2: float) -> None:
    lo, hi = sorted((w1, w2))
    a = body.navy_body_fat_pct("male", height_cm=175, waist_cm=lo, neck_cm=38, hip_cm=None, cfg=CFG)
    b = body.navy_body_fat_pct("male", height_cm=175, waist_cm=hi, neck_cm=38, hip_cm=None, cfg=CFG)
    assert a <= b + 1e-9


# --- Fat and lean mass -----------------------------------------------------------------


def test_fat_and_lean_mass() -> None:
    assert body.fat_mass_kg(80, 20) == pytest.approx(16.0)
    assert body.lean_mass_kg(80, 20) == pytest.approx(64.0)


@given(weights, st.floats(min_value=2, max_value=70))
def test_fat_plus_lean_is_body_weight(weight: float, bf: float) -> None:
    assert body.fat_mass_kg(weight, bf) + body.lean_mass_kg(weight, bf) == pytest.approx(weight)


@pytest.mark.parametrize("bf", [-1, 0, 100, 150])
def test_body_fat_percent_must_be_a_percentage(bf: float) -> None:
    with pytest.raises(ValueError):
        body.fat_mass_kg(80, bf)


# --- Age -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("born", "on", "expected"),
    [
        (date(2000, 6, 15), date(2026, 6, 14), 25),
        (date(2000, 6, 15), date(2026, 6, 15), 26),
        (date(2004, 2, 29), date(2026, 2, 28), 21),  # leap-day birthday falls on 1 March
        (date(2004, 2, 29), date(2026, 3, 1), 22),
    ],
)
def test_age_in_completed_years(born: date, on: date, expected: int) -> None:
    assert body.age_in_years(born, on) == expected


def test_age_rejects_a_future_birth_date() -> None:
    with pytest.raises(ValueError):
        body.age_in_years(date(2030, 1, 1), date(2026, 1, 1))


# --- BMR and TDEE ----------------------------------------------------------------------


@given(weights, heights, ages)
def test_mifflin_ordering_of_the_three_constants(w: float, h: float, a: int) -> None:
    male = metabolic.mifflin_st_jeor(w, h, a, "male", CFG)
    mid = metabolic.mifflin_st_jeor(w, h, a, "average", CFG)
    female = metabolic.mifflin_st_jeor(w, h, a, "female", CFG)
    assert female < mid < male
    assert mid == pytest.approx((male + female) / 2)


@given(weights, weights, heights, ages)
def test_mifflin_rises_with_weight(w1: float, w2: float, h: float, a: int) -> None:
    lo, hi = sorted((w1, w2))
    assert metabolic.mifflin_st_jeor(lo, h, a, "male", CFG) <= metabolic.mifflin_st_jeor(
        hi, h, a, "male", CFG
    )


@pytest.mark.parametrize(("w", "h", "a"), [(0, 170, 30), (70, 0, 30), (70, 170, -1)])
def test_mifflin_rejects_bad_input(w: float, h: float, a: int) -> None:
    with pytest.raises(ValueError):
        metabolic.mifflin_st_jeor(w, h, a, "male", CFG)


def test_katch_mcardle_only_with_measured_or_user_entered_body_fat() -> None:
    assert metabolic.katch_mcardle_allowed("measured")
    assert metabolic.katch_mcardle_allowed("user_entered")
    assert not metabolic.katch_mcardle_allowed("estimated")
    assert not metabolic.katch_mcardle_allowed("calculated")
    assert not metabolic.katch_mcardle_allowed(None)


def test_katch_mcardle_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        metabolic.katch_mcardle(0, CFG)


@pytest.mark.parametrize(
    ("level", "multiplier"),
    [
        ("sedentary", 1.2),
        ("light", 1.375),
        ("moderate", 1.55),
        ("high", 1.725),
        ("very_high", 1.9),
    ],
)
def test_activity_multipliers_come_from_config(level: str, multiplier: float) -> None:
    assert metabolic.activity_multiplier(level, CFG) == multiplier  # type: ignore[arg-type]
    assert metabolic.tdee(2000, level, CFG) == pytest.approx(2000 * multiplier)  # type: ignore[arg-type]


def test_multipliers_increase_with_activity() -> None:
    values = [metabolic.activity_multiplier(level, CFG) for level in metabolic.ACTIVITY_LEVELS]
    assert values == sorted(values)
    assert len(set(values)) == len(values)


def test_tdee_rejects_non_positive_bmr() -> None:
    with pytest.raises(ValueError):
        metabolic.tdee(0, "moderate", CFG)
