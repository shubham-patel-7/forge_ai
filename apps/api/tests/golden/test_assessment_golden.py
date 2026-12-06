"""Science spec §9 golden cases that belong to M1. Expected values are hand-verified.

Each expectation is written out as arithmetic so a reviewer can check it without the code.
"""

from datetime import date

import pytest

from app.domain import body, metabolic, screening
from app.domain.assessment import AssessmentInputs, assess
from app.science import get_science_defaults

CFG = get_science_defaults()


def test_mifflin_male_80kg_175cm_25y() -> None:
    # 10*80 + 6.25*175 - 5*25 + 5 = 800 + 1093.75 - 125 + 5
    assert metabolic.mifflin_st_jeor(80, 175, 25, "male", CFG) == pytest.approx(1773.75)


def test_mifflin_female_60kg_165cm_30y() -> None:
    # 10*60 + 6.25*165 - 5*30 - 161 = 600 + 1031.25 - 150 - 161
    assert metabolic.mifflin_st_jeor(60, 165, 30, "female", CFG) == pytest.approx(1320.25)


def test_mifflin_midpoint_constant_is_halfway_between_the_two() -> None:
    # (5 + -161) / 2 = -78  ->  800 + 1093.75 - 125 - 78
    assert metabolic.mifflin_st_jeor(80, 175, 25, "average", CFG) == pytest.approx(1690.75)


def test_tdee_for_the_male_above_at_moderate_activity() -> None:
    # 1773.75 * 1.55 = 2749.3125
    assert metabolic.tdee(1773.75, "moderate", CFG) == pytest.approx(2749.3125)
    assert round(metabolic.tdee(1773.75, "moderate", CFG)) == 2749


def test_navy_body_fat_male_175cm_waist_85_neck_38() -> None:
    # 495 / (1.0324 - 0.19077*log10(47) + 0.15456*log10(175)) - 450 = 16.94
    value = body.navy_body_fat_pct(
        "male", height_cm=175, waist_cm=85, neck_cm=38, hip_cm=None, cfg=CFG
    )
    assert value == pytest.approx(16.94, abs=0.05)
    assert round(value) == 17


def test_katch_mcardle_reference_value() -> None:
    # 370 + 21.6 * 60 = 1666
    assert metabolic.katch_mcardle(60, CFG) == pytest.approx(1666.0)


def test_eating_disorder_flag_refuses_a_deficit_goal() -> None:
    outcomes = screening.evaluate("scoff", "scoff-style-1", [True, True, False, False, False], CFG)
    assert outcomes == ("ed_positive",)
    restrictions = screening.restrictions([screening.Flag("ed_positive")])
    assert {"no_calorie_deficit", "no_weight_loss_goal", "no_body_weight_features"} <= set(
        restrictions
    )
    assert screening.fat_loss_block(restrictions, bmi=27.0, cfg=CFG) == "eating_screen"


def test_kidney_flag_caps_protein() -> None:
    restrictions = screening.restrictions([screening.Flag("kidney_disease")])
    assert "protein_capped" in restrictions
    assert "no_auto_protein_targets" in restrictions
    assert CFG.rail("max_protein_g_per_kg_kidney_flag") == 2.0


def test_underweight_cannot_set_a_weight_loss_goal() -> None:
    assert screening.fat_loss_block((), bmi=18.4, cfg=CFG) == "underweight"
    assert screening.fat_loss_block((), bmi=18.5, cfg=CFG) is None


def test_under_18_is_blocked() -> None:
    today = date(2026, 11, 14)
    assert not screening.is_adult(date(2008, 11, 15), today, CFG)  # 17 years 364 days
    assert screening.is_adult(date(2008, 11, 14), today, CFG)  # 18th birthday today


def test_full_assessment_for_the_spec_male() -> None:
    result = assess(
        AssessmentInputs(
            age_years=25,
            sex_for_equations="male",
            height_cm=175,
            weight_kg=80,
            weight_source="user_entered",
            waist_cm=85,
            neck_cm=38,
            activity_level="moderate",
        ),
        CFG,
    )
    assert result.missing_inputs == ()
    assert result.bmi is not None and result.bmi.value == pytest.approx(
        26.12, abs=0.01
    )  # 80/1.75^2
    assert result.bmi.source == "calculated"
    assert result.bmi_category == "overweight"
    assert result.whtr is not None and result.whtr.value == pytest.approx(0.486, abs=0.001)
    assert result.bmr_kcal is not None and result.bmr_kcal.value == pytest.approx(1773.75)
    assert result.bmr_kcal.source == "estimated"
    assert result.bmr_kcal.formula_name == "mifflin_st_jeor"
    assert result.tdee_kcal is not None and result.tdee_kcal.value == pytest.approx(2749.3125)
    assert result.tdee_kcal.source == "estimated"
    assert result.body_fat_pct is not None and result.body_fat_pct.source == "estimated"
    assert result.body_fat_pct.formula_name == "us_navy_circumference"
    # 80 kg at 16.94% -> 13.55 kg fat, 66.45 kg lean; both inherit "estimated"
    assert result.fat_mass_kg is not None and result.fat_mass_kg.value == pytest.approx(
        13.55, abs=0.05
    )
    assert result.lean_mass_kg is not None and result.lean_mass_kg.value == pytest.approx(
        66.45, abs=0.05
    )
    assert result.fat_mass_kg.source == "estimated"
    assert result.lean_mass_kg.source == "estimated"
