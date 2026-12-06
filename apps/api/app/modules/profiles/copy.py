"""User-facing safety wording, kept in one place so it can be reviewed as a whole.

Original wording, written for FORGE. It informs and refers; it never diagnoses
(science spec §2.4). NOT YET REVIEWED by a clinician: a launch blocker (science spec §10).
"""

from app.domain.screening import GoalBlock, Outcome

DISCLAIMER = (
    "FORGE gives general fitness guidance. These numbers are estimates, not medical advice."
)

_PARQ_POSITIVE = (
    "One or more of your answers means it is safest to check with a doctor before you start "
    "or step up training. Until you confirm you have been cleared, FORGE will only offer "
    "low-intensity sessions."
)
_PARQ_CLEARED = (
    "You have confirmed that a doctor has cleared you to train, so full programmes are "
    "available. Stop and get medical help if you feel chest pain, severe dizziness or "
    "unusual breathlessness."
)
_ED_POSITIVE = (
    "Thank you for answering honestly. Some of your answers suggest that tracking your "
    "weight or cutting calories may not be helpful for you right now, so FORGE will not "
    "offer calorie deficits, weight-loss goals or body-weight tracking. Training and "
    "maintenance-level guidance are still here for you. If food or how you feel about your "
    "body is causing you distress, a doctor or an eating-disorder support service can help."
)
_SPECIAL = (
    "Because of this, FORGE will not set calorie or protein targets for you automatically. "
    "General information is still available. Please agree any targets with your clinician."
)

GOAL_RESET = " Your goal has been changed from fat loss to maintenance."


def screening_message(
    outcome: Outcome, *, clearance_confirmed: bool, protein_cap_g_per_kg: float
) -> str:
    if outcome == "clear":
        return "Nothing here limits what FORGE can offer you."
    if outcome == "parq_positive":
        return _PARQ_CLEARED if clearance_confirmed else _PARQ_POSITIVE
    if outcome == "ed_positive":
        return _ED_POSITIVE
    if outcome == "kidney_disease":
        return (
            f"{_SPECIAL} Protein suggestions will never go above "
            f"{protein_cap_g_per_kg:g} g per kg of body weight."
        )
    return _SPECIAL


def goal_block_message(block: GoalBlock) -> str:
    if block == "eating_screen":
        return (
            "A weight-loss goal is not available right now because of your answers to the "
            "eating and body-image questions. You can choose maintenance, strength or "
            "performance goals. If you would like support, a doctor or an eating-disorder "
            "support service can help."
        )
    return (
        "A weight-loss goal is not available because your BMI is below the healthy range. "
        "You can choose maintenance, muscle gain or performance goals. If you are unsure, "
        "please speak to a doctor."
    )


BODY_METRICS_HIDDEN = (
    "Body-weight and body-composition numbers are hidden for now. "
    "Your energy estimate is still shown."
)
UNDERWEIGHT = "Your BMI is below the healthy range, so weight-loss goals are not available."
UNDERWEIGHT_GOAL_PAUSED = (
    "Your BMI is below the healthy range, so your fat-loss goal is paused. "
    "Please choose another goal in your profile."
)
