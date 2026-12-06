from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain import screening
from app.domain.screening import Flag
from app.science import get_science_defaults

CFG = get_science_defaults()


# --- Pre-participation (PAR-Q+-style): any "yes" is positive ----------------------------


def test_parq_all_no_is_clear() -> None:
    assert screening.evaluate("parq", "parq-style-1", [False] * 7, CFG) == ("clear",)


@pytest.mark.parametrize("position", range(7))
def test_parq_any_single_yes_is_positive(position: int) -> None:
    answers = [False] * 7
    answers[position] = True
    assert screening.evaluate("parq", "parq-style-1", answers, CFG) == ("parq_positive",)


# --- Eating screen (SCOFF-style): positive at the configured threshold ------------------


@given(st.lists(st.booleans(), min_size=5, max_size=5))
def test_scoff_is_positive_at_two_or_more(answers: list[bool]) -> None:
    expected = ("ed_positive",) if sum(answers) >= 2 else ("clear",)
    assert screening.evaluate("scoff", "scoff-style-1", answers, CFG) == expected


# --- Special situations: one flag per "yes" --------------------------------------------


def test_special_situations_none() -> None:
    assert screening.evaluate("special_situation", "special-situations-1", [False] * 5, CFG) == (
        "clear",
    )


def test_special_situations_map_in_order() -> None:
    for index, outcome in enumerate(screening.SPECIAL_SITUATIONS):
        answers = [False] * 5
        answers[index] = True
        assert screening.evaluate("special_situation", "special-situations-1", answers, CFG) == (
            outcome,
        )


def test_special_situations_can_raise_several_flags() -> None:
    answers = [False, False, True, False, True]
    assert screening.evaluate("special_situation", "special-situations-1", answers, CFG) == (
        "kidney_disease",
        "recent_surgery_injury",
    )


# --- Bad submissions fail loudly --------------------------------------------------------


def test_unknown_version_is_rejected() -> None:
    with pytest.raises(screening.ScreeningError, match="version"):
        screening.evaluate("parq", "parq-style-99", [False] * 7, CFG)


def test_version_must_match_kind() -> None:
    with pytest.raises(screening.ScreeningError, match="version"):
        screening.evaluate("scoff", "parq-style-1", [False] * 7, CFG)


@pytest.mark.parametrize("count", [0, 6, 8])
def test_wrong_number_of_answers_is_rejected(count: int) -> None:
    with pytest.raises(screening.ScreeningError, match="answers"):
        screening.evaluate("parq", "parq-style-1", [False] * count, CFG)


# --- Restrictions ----------------------------------------------------------------------


def test_no_flags_no_restrictions() -> None:
    assert screening.restrictions([]) == ()
    assert screening.restrictions([Flag("clear")]) == ()


def test_parq_positive_limits_intensity_until_clearance() -> None:
    assert screening.restrictions([Flag("parq_positive")]) == ("low_intensity_only",)
    assert screening.restrictions([Flag("parq_positive", clearance_confirmed=True)]) == ()


def test_clearance_does_not_lift_other_flags() -> None:
    restricted = screening.restrictions([Flag("ed_positive", clearance_confirmed=True)])
    assert "no_weight_loss_goal" in restricted
    special = screening.restrictions([Flag("diabetes_medicated", clearance_confirmed=True)])
    assert "no_auto_calorie_targets" in special


@pytest.mark.parametrize("outcome", screening.SPECIAL_SITUATIONS)
def test_every_special_situation_withholds_automatic_targets(outcome: str) -> None:
    restricted = screening.restrictions([Flag(outcome)])  # type: ignore[arg-type]
    assert {"no_auto_calorie_targets", "no_auto_protein_targets"} <= set(restricted)
    assert ("protein_capped" in restricted) == (outcome == "kidney_disease")


def test_restrictions_combine_without_duplicates_in_a_stable_order() -> None:
    flags = [
        Flag("kidney_disease"),
        Flag("ed_positive"),
        Flag("parq_positive"),
        Flag("pregnancy_postpartum"),
    ]
    combined = screening.restrictions(flags)
    assert len(combined) == len(set(combined))
    assert combined == screening.restrictions(list(reversed(flags)))
    assert set(combined) == set(screening.RESTRICTIONS)


# --- Weight-loss goal gate -------------------------------------------------------------


def test_fat_loss_allowed_when_nothing_blocks_it() -> None:
    assert screening.fat_loss_block((), bmi=24.0, cfg=CFG) is None
    assert screening.fat_loss_block((), bmi=None, cfg=CFG) is None


def test_eating_screen_outranks_underweight_as_the_reason() -> None:
    restricted = screening.restrictions([Flag("ed_positive")])
    assert screening.fat_loss_block(restricted, bmi=17.0, cfg=CFG) == "eating_screen"


def test_goal_gate() -> None:
    restricted = screening.restrictions([Flag("ed_positive")])
    assert screening.goal_block("fat_loss", restricted, bmi=24.0, cfg=CFG) == "eating_screen"
    assert screening.goal_block("maintenance", restricted, bmi=24.0, cfg=CFG) is None
    assert screening.goal_block("muscle_gain", (), bmi=17.0, cfg=CFG) is None
    assert screening.goal_block("fat_loss", (), bmi=17.0, cfg=CFG) == "underweight"


# --- Age gate --------------------------------------------------------------------------


@given(st.dates(min_value=date(1930, 1, 1), max_value=date(2026, 11, 14)))
def test_adult_means_completed_min_age_years(born: date) -> None:
    today = date(2026, 11, 14)
    years = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    assert screening.is_adult(born, today, CFG) == (years >= 18)
