"""Safety screening (science spec §2.1). Hard constraints, not preferences.

Answers are evaluated here and then discarded by the caller: only the outcome flag is
ever stored. Nothing in this module diagnoses anything; it decides which features are
safe to offer.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

from app.domain.body import age_in_years
from app.domain.science_config import ScienceDefaults

Kind = Literal["parq", "scoff", "special_situation"]
Outcome = Literal[
    "clear",
    "parq_positive",
    "ed_positive",
    "pregnancy_postpartum",
    "diabetes_medicated",
    "kidney_disease",
    "cardiac_or_hypertension",
    "recent_surgery_injury",
]
Restriction = Literal[
    "low_intensity_only",
    "no_calorie_deficit",
    "no_weight_loss_goal",
    "no_body_weight_features",
    "no_auto_calorie_targets",
    "no_auto_protein_targets",
    "protein_capped",
]
Goal = Literal[
    "fat_loss", "maintenance", "muscle_gain", "recomposition", "athletic_performance", "mobility"
]
GoalBlock = Literal["eating_screen", "underweight"]

# Canonical order, used so the same flags always give the same list.
RESTRICTIONS: tuple[Restriction, ...] = get_args(Restriction)

# The order of answers in the special-situations questionnaire, version 1.
SPECIAL_SITUATIONS: tuple[Outcome, ...] = (
    "pregnancy_postpartum",
    "diabetes_medicated",
    "kidney_disease",
    "cardiac_or_hypertension",
    "recent_surgery_injury",
)


@dataclass(frozen=True, slots=True)
class Questionnaire:
    kind: Kind
    answers_expected: int


# The wording lives in the app, keyed by these versions. Changing the questions means a new
# version here, so a stored outcome always says which questions produced it.
QUESTIONNAIRES: dict[str, Questionnaire] = {
    "parq-style-1": Questionnaire("parq", 7),
    "scoff-style-1": Questionnaire("scoff", 5),
    "special-situations-1": Questionnaire("special_situation", len(SPECIAL_SITUATIONS)),
}


class ScreeningError(ValueError):
    """The submission cannot be evaluated (unknown version or wrong number of answers)."""


@dataclass(frozen=True, slots=True)
class Flag:
    """A stored screening outcome, as the restriction rules need it."""

    outcome: Outcome
    clearance_confirmed: bool = False


def evaluate(
    kind: Kind, version: str, answers: Sequence[bool], cfg: ScienceDefaults
) -> tuple[Outcome, ...]:
    """Turn answers into outcome flags. Special situations can raise several at once."""
    questionnaire = QUESTIONNAIRES.get(version)
    if questionnaire is None or questionnaire.kind != kind:
        raise ScreeningError(f"unknown questionnaire version for {kind}: {version}")
    if len(answers) != questionnaire.answers_expected:
        raise ScreeningError(
            f"{version} needs {questionnaire.answers_expected} answers, got {len(answers)}"
        )

    if kind == "parq":
        return ("parq_positive",) if any(answers) else ("clear",)
    if kind == "scoff":
        positive = sum(answers) >= cfg.rail("scoff_positive_threshold")
        return ("ed_positive",) if positive else ("clear",)
    raised = tuple(o for o, yes in zip(SPECIAL_SITUATIONS, answers, strict=True) if yes)
    return raised or ("clear",)


def restrictions(flags: Iterable[Flag]) -> tuple[Restriction, ...]:
    """Feature restrictions in force for a set of current flags.

    Only the pre-participation flag can be lifted by confirming medical clearance. The
    eating screen and the special situations stay in force until the screen is retaken.
    """
    active: set[Restriction] = set()
    for flag in flags:
        if flag.outcome == "parq_positive":
            if not flag.clearance_confirmed:
                active.add("low_intensity_only")
        elif flag.outcome == "ed_positive":
            active.update(("no_calorie_deficit", "no_weight_loss_goal", "no_body_weight_features"))
        elif flag.outcome in SPECIAL_SITUATIONS:
            active.update(("no_auto_calorie_targets", "no_auto_protein_targets"))
            if flag.outcome == "kidney_disease":
                active.add("protein_capped")
    return tuple(r for r in RESTRICTIONS if r in active)


def fat_loss_block(
    active: Iterable[Restriction], *, bmi: float | None, cfg: ScienceDefaults
) -> GoalBlock | None:
    """Why a weight-loss goal cannot be set, or None when it can."""
    if "no_weight_loss_goal" in set(active):
        return "eating_screen"
    if bmi is not None and bmi < cfg.rail("min_bmi_for_weight_loss_goal"):
        return "underweight"
    return None


def goal_block(
    goal: Goal, active: Iterable[Restriction], *, bmi: float | None, cfg: ScienceDefaults
) -> GoalBlock | None:
    if goal != "fat_loss":
        return None
    return fat_loss_block(active, bmi=bmi, cfg=cfg)


def is_adult(date_of_birth: date, on: date, cfg: ScienceDefaults) -> bool:
    """The launch age gate. A future date of birth is simply not an adult."""
    if date_of_birth > on:
        return False
    return age_in_years(date_of_birth, on) >= cfg.rail("min_age_years")
