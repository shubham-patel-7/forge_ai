from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.assessment import AssessmentInputs, assess
from app.science import get_science_defaults

CFG = get_science_defaults()

FULL = AssessmentInputs(
    age_years=30,
    sex_for_equations="female",
    height_cm=165,
    weight_kg=60,
    weight_source="measured",
    waist_cm=70,
    neck_cm=32,
    hip_cm=95,
    activity_level="light",
)


def _missing(result_missing: tuple[str, ...]) -> set[str]:
    return {entry.split(":")[0] for entry in result_missing}


def test_nothing_known_gives_nothing_and_says_why() -> None:
    result = assess(AssessmentInputs(), CFG)
    assert result.bmi is None and result.bmr_kcal is None and result.tdee_kcal is None
    assert result.whtr is None and result.body_fat_pct is None
    assert result.fat_mass_kg is None and result.lean_mass_kg is None
    assert result.bmi_category is None
    assert {"weight_kg", "height_cm", "date_of_birth", "sex_for_equations", "activity_level"} <= (
        _missing(result.missing_inputs)
    )
    assert all(":" in entry for entry in result.missing_inputs), "every gap carries a reason"


def test_complete_female_profile() -> None:
    result = assess(FULL, CFG)
    assert result.missing_inputs == ()
    assert result.bmi is not None and result.bmi.value == pytest.approx(22.04, abs=0.01)
    assert result.bmi_category == "healthy"
    assert result.bmr_kcal is not None and result.bmr_kcal.value == pytest.approx(1320.25)
    assert result.tdee_kcal is not None
    assert result.tdee_kcal.value == pytest.approx(1320.25 * 1.375)
    assert result.body_fat_pct is not None
    assert result.body_fat_pct.value == pytest.approx(24.86, abs=0.05)


def test_no_weight_means_no_bmi_bmr_or_tdee_but_whtr_still_works() -> None:
    result = assess(replace(FULL, weight_kg=None, weight_source=None), CFG)
    assert result.bmi is None and result.bmr_kcal is None and result.tdee_kcal is None
    assert result.whtr is not None
    assert "weight_kg" in _missing(result.missing_inputs)


def test_no_activity_level_means_bmr_without_tdee() -> None:
    result = assess(replace(FULL, activity_level=None), CFG)
    assert result.bmr_kcal is not None
    assert result.tdee_kcal is None
    assert "activity_level" in _missing(result.missing_inputs)


def test_bmi_cutoff_set_changes_the_category_not_the_number() -> None:
    inputs = replace(FULL, weight_kg=65)  # BMI 23.9
    who = assess(replace(inputs, bmi_cutoff_set="who"), CFG)
    asian = assess(replace(inputs, bmi_cutoff_set="asian"), CFG)
    assert who.bmi == asian.bmi
    assert (who.bmi_category, asian.bmi_category) == ("healthy", "overweight")


def test_bmi_always_carries_the_muscle_caveat() -> None:
    result = assess(FULL, CFG)
    assert result.bmi is not None and result.bmi.caveat is not None
    assert "muscle" in result.bmi.caveat


def test_estimates_are_labelled_as_estimates() -> None:
    result = assess(FULL, CFG)
    for labelled in (result.bmr_kcal, result.tdee_kcal, result.body_fat_pct):
        assert labelled is not None
        assert labelled.source == "estimated"
        assert labelled.formula_name and labelled.formula_version
        assert labelled.caveat


# --- Body fat: a real measurement beats the tape estimate -------------------------------


def test_user_entered_body_fat_is_used_and_keeps_its_label() -> None:
    result = assess(replace(FULL, body_fat_pct=22.0, body_fat_source="user_entered"), CFG)
    assert result.body_fat_pct is not None
    assert result.body_fat_pct.value == 22.0
    assert result.body_fat_pct.source == "user_entered"
    assert result.body_fat_pct.formula_name is None
    assert result.lean_mass_kg is not None and result.lean_mass_kg.source == "user_entered"
    assert result.lean_mass_kg.value == pytest.approx(46.8)


def test_average_sex_gets_no_navy_estimate_and_the_reason() -> None:
    result = assess(replace(FULL, sex_for_equations="average"), CFG)
    assert result.body_fat_pct is None
    assert result.bmr_kcal is not None, "the midpoint constant still gives a BMR"
    assert "body_fat_pct" in _missing(result.missing_inputs)


def test_female_without_hip_gets_no_navy_estimate() -> None:
    result = assess(replace(FULL, hip_cm=None), CFG)
    assert result.body_fat_pct is None
    assert "hip_cm" in _missing(result.missing_inputs)


def test_a_tape_error_is_reported_not_shown() -> None:
    result = assess(replace(FULL, sex_for_equations="male", waist_cm=33, neck_cm=32), CFG)
    assert result.body_fat_pct is None and result.fat_mass_kg is None
    assert "body_fat_pct" in _missing(result.missing_inputs)


# --- BMR equation choice ---------------------------------------------------------------


def test_katch_mcardle_is_used_only_when_asked_for_and_body_fat_is_real() -> None:
    measured = replace(FULL, body_fat_pct=22.0, body_fat_source="measured")
    default = assess(measured, CFG)
    assert default.bmr_kcal is not None and default.bmr_kcal.formula_name == "mifflin_st_jeor"

    chosen = assess(replace(measured, bmr_equation="katch_mcardle"), CFG)
    assert chosen.bmr_kcal is not None
    assert chosen.bmr_kcal.formula_name == "katch_mcardle"
    assert chosen.bmr_kcal.value == pytest.approx(370 + 21.6 * 46.8)
    assert chosen.tdee_kcal is not None
    assert chosen.tdee_kcal.value == pytest.approx((370 + 21.6 * 46.8) * 1.375)


def test_katch_mcardle_is_never_fed_an_estimated_body_fat() -> None:
    result = assess(replace(FULL, bmr_equation="katch_mcardle"), CFG)  # only a Navy estimate exists
    assert result.bmr_kcal is not None
    assert result.bmr_kcal.formula_name == "mifflin_st_jeor"
    assert result.bmr_kcal.caveat is not None and "Katch-McArdle" in result.bmr_kcal.caveat

    scale = assess(
        replace(FULL, bmr_equation="katch_mcardle", body_fat_pct=22.0, body_fat_source="estimated"),
        CFG,
    )
    assert scale.bmr_kcal is not None and scale.bmr_kcal.formula_name == "mifflin_st_jeor"


@given(
    st.floats(min_value=35, max_value=250),
    st.floats(min_value=130, max_value=220),
    st.integers(min_value=18, max_value=95),
    st.sampled_from(["male", "female", "average"]),
    st.sampled_from(["sedentary", "light", "moderate", "high", "very_high"]),
)
def test_tdee_is_never_below_bmr(
    weight: float, height: float, age: int, sex: str, level: str
) -> None:
    result = assess(
        AssessmentInputs(
            age_years=age,
            sex_for_equations=sex,  # type: ignore[arg-type]
            height_cm=height,
            weight_kg=weight,
            weight_source="user_entered",
            activity_level=level,  # type: ignore[arg-type]
        ),
        CFG,
    )
    assert result.bmr_kcal is not None and result.tdee_kcal is not None
    assert result.tdee_kcal.value >= result.bmr_kcal.value
