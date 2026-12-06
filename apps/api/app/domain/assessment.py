"""Assembles the assessment (science spec §3) from whatever the user has provided.

A metric whose inputs are missing is absent and the reason is listed. Nothing is guessed,
and an estimate is never labelled as a measurement.
"""

from dataclasses import dataclass

from app.domain import body, metabolic
from app.domain.labelled import Labelled, Source
from app.domain.science_config import ScienceDefaults

BMI_CAVEAT = "BMI does not distinguish muscle from fat. It is not used to set your targets."
NAVY_CAVEAT = "Estimated from tape measurements. Typical error is several percentage points."
BMR_CAVEAT = "Estimated from a prediction equation, not measured."
TDEE_CAVEAT = (
    "A starting estimate. It already includes your planned training, "
    "so logged workouts are not added on top."
)
KATCH_FALLBACK = (
    " Katch-McArdle needs a measured or entered body-fat value, "
    "so Mifflin-St Jeor was used instead."
)


@dataclass(frozen=True, slots=True)
class AssessmentInputs:
    age_years: int | None = None
    sex_for_equations: metabolic.SexConstant | None = None
    height_cm: float | None = None
    weight_kg: float | None = None
    weight_source: Source | None = None
    waist_cm: float | None = None
    neck_cm: float | None = None
    hip_cm: float | None = None
    # A body-fat value the user has on record (scan, callipers, their own figure).
    body_fat_pct: float | None = None
    body_fat_source: Source | None = None
    activity_level: metabolic.ActivityLevel | None = None
    bmi_cutoff_set: body.CutoffSet = "who"
    bmr_equation: metabolic.BmrEquation = "mifflin_st_jeor"


@dataclass(frozen=True, slots=True)
class AssessmentResult:
    bmi: Labelled | None
    bmi_category: body.BmiCategory | None
    whtr: Labelled | None
    whtr_band: body.WhtrBand | None
    body_fat_pct: Labelled | None
    fat_mass_kg: Labelled | None
    lean_mass_kg: Labelled | None
    bmr_kcal: Labelled | None
    tdee_kcal: Labelled | None
    # "<input>: <what it is needed for>", in a stable order.
    missing_inputs: tuple[str, ...]


def _body_fat(
    inputs: AssessmentInputs, cfg: ScienceDefaults, missing: dict[str, str]
) -> Labelled | None:
    if inputs.body_fat_pct is not None:
        source: Source = inputs.body_fat_source or "user_entered"
        return Labelled(inputs.body_fat_pct, "percent", source)

    sex = inputs.sex_for_equations
    if sex is None or inputs.height_cm is None or inputs.waist_cm is None or inputs.neck_cm is None:
        if inputs.waist_cm is None:
            missing.setdefault(
                "waist_cm", "needed for waist-to-height ratio and the body-fat estimate"
            )
        if inputs.neck_cm is None:
            missing.setdefault("neck_cm", "needed for the body-fat estimate")
        return None
    if sex == "average":
        missing["body_fat_pct"] = (
            "the tape-measure estimate needs the male or female equation; "
            "enter a body-fat value if you have one"
        )
        return None
    if sex == "female" and inputs.hip_cm is None:
        missing["hip_cm"] = "needed for the body-fat estimate"
        return None
    try:
        value = body.navy_body_fat_pct(
            sex,
            height_cm=inputs.height_cm,
            waist_cm=inputs.waist_cm,
            neck_cm=inputs.neck_cm,
            hip_cm=inputs.hip_cm,
            cfg=cfg,
        )
    except body.InvalidMeasurementError:
        missing["body_fat_pct"] = (
            "your tape measurements do not give a believable estimate; please re-measure"
        )
        return None
    return Labelled(value, "percent", "estimated", *body.NAVY_FORMULA, NAVY_CAVEAT)


def _bmr(
    inputs: AssessmentInputs, lean_mass: Labelled | None, cfg: ScienceDefaults
) -> Labelled | None:
    wants_katch = inputs.bmr_equation == "katch_mcardle"
    if wants_katch and lean_mass is not None and metabolic.katch_mcardle_allowed(lean_mass.source):
        value = metabolic.katch_mcardle(lean_mass.value, cfg)
        return Labelled(value, "kcal/day", "estimated", *metabolic.KATCH_FORMULA, BMR_CAVEAT)

    if (
        inputs.weight_kg is None
        or inputs.height_cm is None
        or inputs.age_years is None
        or inputs.sex_for_equations is None
    ):
        return None
    value = metabolic.mifflin_st_jeor(
        inputs.weight_kg, inputs.height_cm, inputs.age_years, inputs.sex_for_equations, cfg
    )
    caveat = BMR_CAVEAT + (KATCH_FALLBACK if wants_katch else "")
    return Labelled(value, "kcal/day", "estimated", *metabolic.MIFFLIN_FORMULA, caveat)


def assess(inputs: AssessmentInputs, cfg: ScienceDefaults) -> AssessmentResult:
    missing: dict[str, str] = {}
    if inputs.weight_kg is None:
        missing["weight_kg"] = "needed for BMI, BMR and TDEE"
    if inputs.height_cm is None:
        missing["height_cm"] = "needed for BMI, BMR and waist-to-height ratio"
    if inputs.age_years is None:
        missing["date_of_birth"] = "needed for BMR"
    if inputs.sex_for_equations is None:
        missing["sex_for_equations"] = "needed to choose the BMR equation constant"
    if inputs.activity_level is None:
        missing["activity_level"] = "needed for TDEE"

    bmi: Labelled | None = None
    category: body.BmiCategory | None = None
    if inputs.weight_kg is not None and inputs.height_cm is not None:
        value = body.bmi(inputs.weight_kg, inputs.height_cm)
        bmi = Labelled(value, "kg/m^2", "calculated", *body.BMI_FORMULA, BMI_CAVEAT)
        category = body.bmi_category(value, inputs.bmi_cutoff_set, cfg)

    whtr: Labelled | None = None
    band: body.WhtrBand | None = None
    if inputs.waist_cm is not None and inputs.height_cm is not None:
        ratio = body.waist_to_height_ratio(inputs.waist_cm, inputs.height_cm)
        whtr = Labelled(ratio, "ratio", "calculated", *body.WHTR_FORMULA)
        band = body.whtr_band(ratio, cfg)

    body_fat = _body_fat(inputs, cfg, missing)

    fat_mass: Labelled | None = None
    lean_mass: Labelled | None = None
    if body_fat is not None and inputs.weight_kg is not None:
        # Derived values inherit the label of the body-fat figure they came from.
        fat_mass = Labelled(
            body.fat_mass_kg(inputs.weight_kg, body_fat.value),
            "kg",
            body_fat.source,
            *body.COMPOSITION_FORMULA,
            body_fat.caveat,
        )
        lean_mass = Labelled(
            body.lean_mass_kg(inputs.weight_kg, body_fat.value),
            "kg",
            body_fat.source,
            *body.COMPOSITION_FORMULA,
            body_fat.caveat,
        )

    bmr = _bmr(inputs, lean_mass, cfg)
    tdee: Labelled | None = None
    if bmr is not None and inputs.activity_level is not None:
        tdee = Labelled(
            metabolic.tdee(bmr.value, inputs.activity_level, cfg),
            "kcal/day",
            "estimated",
            *metabolic.TDEE_FORMULA,
            TDEE_CAVEAT,
        )

    return AssessmentResult(
        bmi=bmi,
        bmi_category=category,
        whtr=whtr,
        whtr_band=band,
        body_fat_pct=body_fat,
        fat_mass_kg=fat_mass,
        lean_mass_kg=lean_mass,
        bmr_kcal=bmr,
        tdee_kcal=tdee,
        missing_inputs=tuple(f"{name}: {reason}" for name, reason in missing.items()),
    )
