"""Safety rails must match science spec §2 and may never be weaker (rule 10, rule 13).

The numbers below are the science-spec values, written here by hand as the reference.
If the spec changes, change the spec, the YAML and this file in the same reviewed PR.
"""

import pytest

from app.science import get_science_defaults

# key -> (spec value, direction in which the config may NOT move)
SPEC = {
    "min_age_years": (18, "lower"),
    "min_daily_calories_male_kcal": (1500, "lower"),
    "min_daily_calories_female_kcal": (1200, "lower"),
    "max_deficit_pct_of_maintenance": (25, "higher"),
    "max_planned_loss_rate_pct_bw_per_week": (1.0, "higher"),
    "observed_loss_flag_pct_bw_per_week": (1.25, "higher"),
    "observed_loss_flag_consecutive_weeks": (2, "higher"),
    "low_energy_availability_kcal_per_kg_ffm": (30, "lower"),
    "max_weekly_hard_sets_per_muscle": (25, "higher"),
    "max_single_load_jump_pct": (10, "higher"),
    "min_rir_heavy_barbell_without_spotter": (1, "lower"),
    "max_protein_g_per_kg_kidney_flag": (2.0, "higher"),
    "scoff_positive_threshold": (2, "higher"),
    "min_bmi_for_weight_loss_goal": (18.5, "lower"),
}


def test_every_spec_rail_is_configured_and_nothing_extra() -> None:
    assert set(get_science_defaults().safety_rails) == set(SPEC)


@pytest.mark.parametrize("key", sorted(SPEC))
def test_rail_is_not_weaker_than_the_science_spec(key: str) -> None:
    spec_value, weaker = SPEC[key]
    actual = get_science_defaults().rail(key)
    if weaker == "lower":
        assert actual >= spec_value, f"{key} is weaker than the science spec"
    else:
        assert actual <= spec_value, f"{key} is weaker than the science spec"


@pytest.mark.parametrize("key", sorted(SPEC))
def test_m0_ships_the_exact_spec_defaults(key: str) -> None:
    assert get_science_defaults().rail(key) == SPEC[key][0]


def test_nothing_claims_review_it_has_not_had() -> None:
    defaults = get_science_defaults()
    assert defaults.unreviewed() == sorted(SPEC), "review fields must stay null until sign-off"
