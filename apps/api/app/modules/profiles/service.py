"""Profile, safety screening, measurements and the assessment."""

import base64
from dataclasses import asdict
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.common.ids import uuid7
from app.common.schemas import LabelledValue, SafetyNotice
from app.common.time import local_today, utcnow, zone
from app.db.models import (
    AssessmentSnapshot,
    BodyMeasurement,
    SafetyScreening,
    UserLimitation,
    UserPreferences,
    UserProfile,
)
from app.deps import AuthContext, RequestInfo
from app.domain import body, screening
from app.domain.assessment import AssessmentInputs, AssessmentResult, assess
from app.domain.labelled import Labelled
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError
from app.modules.nutrition import service as nutrition
from app.modules.profiles import copy
from app.modules.profiles.schemas import (
    Assessment,
    Limitations,
    Measurement,
    Profile,
    ScreeningResult,
    ScreeningSubmission,
)

# Plausible ranges for a tape or a body-fat reading. Outside these it is a typing error.
MEASUREMENT_RANGES: dict[str, tuple[float, float]] = {
    "waist_cm": (30, 250),
    "neck_cm": (15, 80),
    "hip_cm": (40, 250),
    "body_fat_pct": (2, 70),
}
MEASUREMENT_WORDS: dict[str, tuple[str, str]] = {
    "waist_cm": ("Waist", "cm"),
    "neck_cm": ("Neck", "cm"),
    "hip_cm": ("Hips", "cm"),
    "body_fat_pct": ("Body fat", "%"),
}
BODY_METRICS = ("bmi", "whtr", "body_fat_pct", "fat_mass_kg", "lean_mass_kg")
SNAPSHOT_METRICS = (*BODY_METRICS, "bmr_kcal", "tdee_kcal")


# --- Profile ---------------------------------------------------------------------------


async def _profile_row(session: AsyncSession, user_id: UUID) -> UserProfile:
    result = await session.execute(select(UserProfile).where(UserProfile.user_id == user_id))
    return result.scalar_one()


def to_profile(row: UserProfile) -> Profile:
    return Profile.model_validate(
        {
            "date_of_birth": row.date_of_birth,
            "sex_for_equations": row.sex_for_equations,
            "height_cm": float(row.height_cm) if row.height_cm is not None else None,
            "experience_level": row.experience_level,
            "training_age_months": row.training_age_months,
            "activity_level": row.activity_level,
            "primary_goal": row.primary_goal,
            "diet_type": row.diet_type,
            "training_days_per_week": row.training_days_per_week,
            "session_duration_min": row.session_duration_min,
            "region": row.region,
            "timezone": row.timezone,
        }
    )


async def get_profile(session: AsyncSession, ctx: AuthContext) -> Profile:
    row = await _profile_row(session, ctx.user_id)
    if row.onboarding_completed_at is None:
        # The details carry what registration already stored, so a client finishing
        # onboarding on another device does not have to ask for it again.
        raise ApiError(
            404,
            "profile_not_found",
            "Onboarding has not been completed yet.",
            {"date_of_birth": row.date_of_birth.isoformat(), "timezone": row.timezone},
        )
    return to_profile(row)


async def _bmi(session: AsyncSession, user_id: UUID, height_cm: float | None) -> float | None:
    weight = await nutrition.latest_weight(session, user_id)
    if weight is None or height_cm is None:
        return None
    return body.bmi(float(weight.weight_kg), height_cm)


async def put_profile(
    session: AsyncSession, ctx: AuthContext, cfg: ScienceDefaults, body_in: Profile
) -> Profile:
    zone(body_in.timezone)
    if not screening.is_adult(body_in.date_of_birth, local_today(body_in.timezone), cfg):
        raise ApiError(403, "age_restricted", "FORGE is for adults aged 18 and over.")

    active = screening.restrictions(await current_flags(session, ctx.user_id))
    block = screening.goal_block(
        body_in.primary_goal,
        active,
        bmi=await _bmi(session, ctx.user_id, body_in.height_cm),
        cfg=cfg,
    )
    if block is not None:
        raise ApiError(422, "goal_not_available", copy.goal_block_message(block), {"reason": block})

    row = await _profile_row(session, ctx.user_id)
    for field, value in body_in.model_dump().items():
        setattr(row, field, value)
    if row.onboarding_completed_at is None:
        row.onboarding_completed_at = utcnow()
    await session.commit()
    return to_profile(row)


# --- Screening -------------------------------------------------------------------------


async def _current_rows(session: AsyncSession, user_id: UUID) -> list[SafetyScreening]:
    """Rows of the newest submission for each kind of screen."""
    result = await session.execute(
        select(SafetyScreening)
        .where(SafetyScreening.user_id == user_id)
        .order_by(SafetyScreening.completed_at.desc(), SafetyScreening.id.desc())
    )
    newest: dict[str, UUID] = {}
    rows: list[SafetyScreening] = []
    for row in result.scalars():
        if newest.setdefault(row.kind, row.submission_id) == row.submission_id:
            rows.append(row)
    return rows


async def current_flags(session: AsyncSession, user_id: UUID) -> list[screening.Flag]:
    return [
        screening.Flag(row.outcome_flag, row.clearance_confirmed)  # type: ignore[arg-type]
        for row in await _current_rows(session, user_id)
    ]


def _result(row: SafetyScreening, cfg: ScienceDefaults, extra: str = "") -> ScreeningResult:
    flag = screening.Flag(row.outcome_flag, row.clearance_confirmed)  # type: ignore[arg-type]
    message = copy.screening_message(
        flag.outcome,
        clearance_confirmed=flag.clearance_confirmed,
        protein_cap_g_per_kg=cfg.rail("max_protein_g_per_kg_kidney_flag"),
    )
    return ScreeningResult(
        kind=row.kind,
        outcome=flag.outcome,
        acknowledged=row.acknowledged,
        clearance_confirmed=row.clearance_confirmed,
        restrictions=list(screening.restrictions([flag])),
        message=message + extra,
        completed_at=row.completed_at,
    )


async def submit_screening(
    session: AsyncSession,
    ctx: AuthContext,
    cfg: ScienceDefaults,
    info: RequestInfo,
    submission: ScreeningSubmission,
) -> list[ScreeningResult]:
    """Evaluate the answers, store the outcome flags and throw the answers away."""
    try:
        outcomes = screening.evaluate(
            submission.kind, submission.questionnaire_version, submission.answers, cfg
        )
    except screening.ScreeningError as exc:
        raise ApiError(422, "invalid_screening", str(exc)) from None

    submission_id = uuid7()
    rows = [
        SafetyScreening(
            id=uuid7(),
            user_id=ctx.user_id,
            submission_id=submission_id,
            kind=submission.kind,
            outcome_flag=outcome,
            acknowledged=submission.acknowledged,
            questionnaire_version=submission.questionnaire_version,
        )
        for outcome in outcomes
    ]
    session.add_all(rows)

    # A positive eating screen removes an existing weight-loss goal, and says so.
    extra = ""
    if "ed_positive" in outcomes:
        profile = await _profile_row(session, ctx.user_id)
        if profile.primary_goal == "fat_loss":
            profile.primary_goal = "maintenance"
            extra = copy.GOAL_RESET

    # The audit trail records that a screen was taken, never its outcome.
    audit.record(
        session,
        action="screening.submitted",
        user_id=ctx.user_id,
        info=info,
        meta={"kind": submission.kind},
    )
    await session.commit()
    for row in rows:
        await session.refresh(row)
    return [_result(row, cfg, extra) for row in rows]


async def confirm_clearance(
    session: AsyncSession, ctx: AuthContext, cfg: ScienceDefaults, info: RequestInfo
) -> ScreeningResult:
    """Record the user's statement that a doctor has cleared them. A new row: history is kept."""
    current = [r for r in await _current_rows(session, ctx.user_id) if r.kind == "parq"]
    if not current or current[0].outcome_flag != "parq_positive":
        raise ApiError(409, "nothing_to_clear", "There is no health-check flag to clear.")
    previous = current[0]
    if previous.clearance_confirmed:
        return _result(previous, cfg)
    row = SafetyScreening(
        id=uuid7(),
        user_id=ctx.user_id,
        submission_id=uuid7(),
        kind="parq",
        outcome_flag="parq_positive",
        acknowledged=True,
        clearance_confirmed=True,
        questionnaire_version=previous.questionnaire_version,
    )
    session.add(row)
    audit.record(
        session,
        action="screening.clearance_confirmed",
        user_id=ctx.user_id,
        info=info,
        meta={"kind": "parq"},
    )
    await session.commit()
    await session.refresh(row)
    return _result(row, cfg)


async def get_screening(
    session: AsyncSession, ctx: AuthContext, cfg: ScienceDefaults
) -> list[ScreeningResult]:
    return [_result(row, cfg) for row in await _current_rows(session, ctx.user_id)]


# --- Limitations -----------------------------------------------------------------------


async def get_limitations(session: AsyncSession, ctx: AuthContext) -> Limitations:
    result = await session.execute(
        select(UserLimitation.limitation_tag)
        .where(UserLimitation.user_id == ctx.user_id, UserLimitation.active.is_(True))
        .order_by(UserLimitation.limitation_tag)
    )
    return Limitations(active=list(result.scalars()))


async def put_limitations(
    session: AsyncSession, ctx: AuthContext, body_in: Limitations
) -> Limitations:
    wanted = set(body_in.active)
    result = await session.execute(
        select(UserLimitation).where(UserLimitation.user_id == ctx.user_id)
    )
    existing = {row.limitation_tag: row for row in result.scalars()}
    for tag, row in existing.items():
        row.active = tag in wanted
    for tag in wanted - set(existing):
        session.add(UserLimitation(user_id=ctx.user_id, limitation_tag=tag, active=True))
    await session.commit()
    return await get_limitations(session, ctx)


# --- Measurements ----------------------------------------------------------------------


def to_measurement(row: BodyMeasurement) -> Measurement:
    return Measurement(
        local_date=row.local_date,
        timezone=row.timezone,
        metric=row.metric,
        value=float(row.value),
        source=row.source,
    )


async def put_measurement(
    session: AsyncSession, ctx: AuthContext, body_in: Measurement
) -> Measurement:
    low, high = MEASUREMENT_RANGES[body_in.metric]
    if not low <= body_in.value <= high:
        name, unit = MEASUREMENT_WORDS[body_in.metric]
        raise ApiError(
            422,
            "implausible_measurement",
            f"{name} should be between {low:g} and {high:g} {unit}. Please check the value.",
            {"metric": body_in.metric, "min": low, "max": high},
        )
    if body_in.local_date > local_today(body_in.timezone) + timedelta(days=1):
        raise ApiError(422, "date_in_future", "A measurement cannot be dated in the future.")
    values = {"timezone": body_in.timezone, "value": body_in.value, "source": body_in.source}
    stmt = (
        insert(BodyMeasurement)
        .values(
            id=uuid7(),
            user_id=ctx.user_id,
            local_date=body_in.local_date,
            metric=body_in.metric,
            **values,
        )
        .on_conflict_do_update(index_elements=["user_id", "local_date", "metric"], set_=values)
        .returning(BodyMeasurement)
    )
    row = (await session.execute(stmt)).scalar_one()
    await session.commit()
    await session.refresh(row)
    return to_measurement(row)


def _encode_cursor(row: BodyMeasurement) -> str:
    return base64.urlsafe_b64encode(f"{row.local_date.isoformat()}|{row.metric}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[date, str]:
    try:
        day, metric = base64.urlsafe_b64decode(cursor.encode()).decode().split("|", 1)
        return date.fromisoformat(day), metric
    except ValueError:
        raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None


async def list_measurements(
    session: AsyncSession, ctx: AuthContext, *, metric: str | None, cursor: str | None, limit: int
) -> tuple[list[Measurement], str | None]:
    stmt = select(BodyMeasurement).where(BodyMeasurement.user_id == ctx.user_id)
    if metric is not None:
        if metric not in MEASUREMENT_RANGES:
            raise ApiError(422, "unknown_metric", "Unknown measurement metric.")
        stmt = stmt.where(BodyMeasurement.metric == metric)
    if cursor is not None:
        day, last_metric = _decode_cursor(cursor)
        stmt = stmt.where(
            (BodyMeasurement.local_date < day)
            | ((BodyMeasurement.local_date == day) & (BodyMeasurement.metric > last_metric))
        )
    stmt = stmt.order_by(BodyMeasurement.local_date.desc(), BodyMeasurement.metric).limit(limit + 1)
    rows = list((await session.execute(stmt)).scalars())
    next_cursor = _encode_cursor(rows[limit - 1]) if len(rows) > limit else None
    return [to_measurement(r) for r in rows[:limit]], next_cursor


async def _latest_measurements(session: AsyncSession, user_id: UUID) -> dict[str, BodyMeasurement]:
    result = await session.execute(
        select(BodyMeasurement)
        .where(BodyMeasurement.user_id == user_id)
        .ext(distinct_on(BodyMeasurement.metric))
        .order_by(BodyMeasurement.metric, BodyMeasurement.local_date.desc())
    )
    return {row.metric: row for row in result.scalars()}


# --- Assessment ------------------------------------------------------------------------


def _labelled(value: Labelled | None, digits: int = 2) -> LabelledValue | None:
    if value is None:
        return None
    return LabelledValue(
        value=round(value.value, digits),
        unit=value.unit,
        source=value.source,
        formula_name=value.formula_name,
        formula_version=value.formula_version,
        caveat=value.caveat,
    )


async def assessment_inputs(
    session: AsyncSession, user_id: UUID
) -> tuple[AssessmentInputs, UserProfile]:
    profile = await _profile_row(session, user_id)
    prefs = (
        await session.execute(select(UserPreferences).where(UserPreferences.user_id == user_id))
    ).scalar_one()
    weight = await nutrition.latest_weight(session, user_id)
    latest = await _latest_measurements(session, user_id)

    def measured(metric: str) -> float | None:
        return float(latest[metric].value) if metric in latest else None

    body_fat = latest.get("body_fat_pct")
    inputs = AssessmentInputs(
        age_years=body.age_in_years(profile.date_of_birth, local_today(profile.timezone)),
        sex_for_equations=profile.sex_for_equations,  # type: ignore[arg-type]
        height_cm=float(profile.height_cm) if profile.height_cm is not None else None,
        weight_kg=float(weight.weight_kg) if weight else None,
        weight_source=weight.source if weight else None,  # type: ignore[arg-type]
        waist_cm=measured("waist_cm"),
        neck_cm=measured("neck_cm"),
        hip_cm=measured("hip_cm"),
        body_fat_pct=float(body_fat.value) if body_fat else None,
        body_fat_source=body_fat.source if body_fat else None,  # type: ignore[arg-type]
        activity_level=profile.activity_level,  # type: ignore[arg-type]
        bmi_cutoff_set=prefs.bmi_cutoff_set,  # type: ignore[arg-type]
        bmr_equation=prefs.bmr_equation,  # type: ignore[arg-type]
    )
    return inputs, profile


async def _snapshot(
    session: AsyncSession, user_id: UUID, inputs: AssessmentInputs, result: AssessmentResult
) -> None:
    """Keep an immutable record of each value shown, written only when it changes."""
    latest_rows = await session.execute(
        select(AssessmentSnapshot)
        .where(AssessmentSnapshot.user_id == user_id)
        .ext(distinct_on(AssessmentSnapshot.metric))
        .order_by(AssessmentSnapshot.metric, AssessmentSnapshot.created_at.desc())
    )
    latest = {row.metric: row for row in latest_rows.scalars()}
    changed = False
    for metric in SNAPSHOT_METRICS:
        value: Labelled | None = getattr(result, metric)
        if value is None:
            continue
        rounded = Decimal(str(round(value.value, 4)))
        previous = latest.get(metric)
        if (
            previous is not None
            and previous.value == rounded
            and previous.source == value.source
            and previous.formula_name == value.formula_name
            and previous.formula_version == value.formula_version
        ):
            continue
        session.add(
            AssessmentSnapshot(
                user_id=user_id,
                metric=metric,
                value=rounded,
                source=value.source,
                formula_name=value.formula_name,
                formula_version=value.formula_version,
                inputs=asdict(inputs),
            )
        )
        changed = True
    if changed:
        await session.commit()


async def get_assessment(
    session: AsyncSession, ctx: AuthContext, cfg: ScienceDefaults
) -> Assessment:
    inputs, profile = await assessment_inputs(session, ctx.user_id)
    result = assess(inputs, cfg)
    active = screening.restrictions(await current_flags(session, ctx.user_id))
    await _snapshot(session, ctx.user_id, inputs, result)

    notices: list[SafetyNotice] = []
    hide_body = "no_body_weight_features" in active
    if hide_body:
        notices.append(SafetyNotice(code="body_metrics_hidden", message=copy.BODY_METRICS_HIDDEN))
    elif (
        result.bmi is not None
        and screening.fat_loss_block(active, bmi=result.bmi.value, cfg=cfg) == "underweight"
    ):
        paused = profile.primary_goal == "fat_loss"
        notices.append(
            SafetyNotice(
                code="fat_loss_goal_paused" if paused else "weight_loss_unavailable",
                message=copy.UNDERWEIGHT_GOAL_PAUSED if paused else copy.UNDERWEIGHT,
            )
        )

    def shown(value: Labelled | None, digits: int = 2) -> LabelledValue | None:
        return None if hide_body else _labelled(value, digits)

    return Assessment(
        bmi=shown(result.bmi),
        bmi_category=None if hide_body else result.bmi_category,
        whtr=shown(result.whtr, 4),
        whtr_band=None if hide_body else result.whtr_band,
        body_fat_pct=shown(result.body_fat_pct),
        fat_mass_kg=shown(result.fat_mass_kg),
        lean_mass_kg=shown(result.lean_mass_kg),
        bmr_kcal=_labelled(result.bmr_kcal),
        tdee_kcal=_labelled(result.tdee_kcal),
        missing_inputs=[] if hide_body else list(result.missing_inputs),
        safety_notices=notices,
        disclaimer=copy.DISCLAIMER,
    )
