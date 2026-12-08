"""Goals, calorie and macro targets, habits and adaptive maintenance (M6, ADR 0015).

Numbers come from `domain.macros` and `domain.maintenance`; this module gathers the inputs,
enforces the screening restrictions (science spec §2.1) and stores immutable history.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.schemas import LabelledValue, RailNotice
from app.common.time import local_today
from app.db.models import (
    CalorieTarget,
    DayTypeTarget,
    HabitLog,
    HabitTarget,
    MaintenanceEstimate,
    NutritionDay,
    NutritionGoal,
    UserPreferences,
    UserProfile,
    WeightLog,
)
from app.domain import macros as mc
from app.domain import maintenance as mt
from app.domain import screening
from app.domain.assessment import assess
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError, not_found
from app.modules.nutrition import schemas as s
from app.modules.profiles import copy
from app.modules.profiles.service import assessment_inputs, current_flags
from app.modules.programs.service import week_intensities

WORDING = (
    "Based on what you logged. Logging is rarely perfect, so keep logging consistently "
    "before making big changes."
)
INSUFFICIENT = {
    "window_too_short": "Not enough days yet: the estimate needs at least {days} days of "
    "logging and weigh-ins.",
    "too_few_complete_days": "Fewer than {share}% of days were marked as completely logged.",
    "too_few_weigh_ins": "Fewer than {weigh_ins} weigh-ins a week.",
}
NOT_AUTO = "Targets are not set automatically for you. " + copy.DISCLAIMER


@dataclass(frozen=True, slots=True)
class Context:
    person: mc.Person
    formula_tdee: float | None
    bmr: float | None
    profile: UserProfile
    prefs: UserPreferences
    restrictions: tuple[screening.Restriction, ...]
    missing: tuple[str, ...]


async def context(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, weight_kg: float | None = None
) -> Context:
    inputs, profile = await assessment_inputs(session, user_id)
    if weight_kg is not None:
        inputs = type(inputs)(**{**inputs.__dict__, "weight_kg": weight_kg})
    result = assess(inputs, cfg)
    prefs = (
        await session.execute(select(UserPreferences).where(UserPreferences.user_id == user_id))
    ).scalar_one()
    trusted = inputs.body_fat_source in ("measured", "user_entered")
    person = mc.Person(
        weight_kg=inputs.weight_kg or 0.0,
        sex=inputs.sex_for_equations or "average",
        bmi=result.bmi.value if result.bmi else None,
        diet_type=profile.diet_type,
        body_fat_pct=result.body_fat_pct.value if trusted and result.body_fat_pct else None,
        lean_mass_kg=result.lean_mass_kg.value if trusted and result.lean_mass_kg else None,
        experience=profile.experience_level or "intermediate",
    )
    restrictions = screening.restrictions(await current_flags(session, user_id))
    missing = tuple(m for m in result.missing_inputs if not m.startswith(("waist", "neck", "hip")))
    return Context(
        person,
        result.tdee_kcal.value if result.tdee_kcal else None,
        result.bmr_kcal.value if result.bmr_kcal else None,
        profile,
        prefs,
        restrictions,
        missing,
    )


def _withheld(ctx: Context, goal_type: str, cfg: ScienceDefaults) -> str | None:
    """Why targets cannot be set automatically, or None when they can."""
    if "no_auto_calorie_targets" in ctx.restrictions:
        return copy.screening_message(
            "kidney_disease" if "protein_capped" in ctx.restrictions else "pregnancy_postpartum",
            clearance_confirmed=False,
            protein_cap_g_per_kg=cfg.rail("max_protein_g_per_kg_kidney_flag"),
        )
    block = screening.goal_block(goal_type, ctx.restrictions, bmi=ctx.person.bmi, cfg=cfg)  # type: ignore[arg-type]
    return copy.goal_block_message(block) if block else None


async def _current_target(session: AsyncSession, user_id: UUID) -> CalorieTarget | None:
    return (
        await session.execute(
            select(CalorieTarget)
            .join(NutritionGoal, NutritionGoal.id == CalorieTarget.nutrition_goal_id)
            .where(CalorieTarget.user_id == user_id, NutritionGoal.status == "active")
            .order_by(CalorieTarget.effective_from.desc(), CalorieTarget.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _maintenance(
    session: AsyncSession, user_id: UUID, ctx: Context
) -> tuple[float | None, str]:
    """An approved observed estimate wins over the formula (science spec §6.1)."""
    current = await _current_target(session, user_id)
    if current is not None and current.maintenance_source == "observed":
        return float(current.maintenance_kcal), "observed"
    return ctx.formula_tdee, "formula"


def _labelled_maintenance(kcal: float, source: str) -> LabelledValue:
    formula = (
        ("observed_intake_and_weight", mt.ENGINE_VERSION)
        if source == "observed"
        else ("bmr_x_activity_multiplier", "1")
    )
    return LabelledValue(
        value=round(kcal),
        unit="kcal/day",
        source="estimated",
        formula_name=formula[0],
        formula_version=formula[1],
        caveat=WORDING
        if source == "observed"
        else "A prediction equation; replaced by what you log once there is enough data.",
    )


def _goal_input(body: s.GoalRequest | s.CalculateRequest) -> mc.GoalInput:
    return mc.GoalInput(
        body.goal_type,
        body.deficit_input_kind,
        body.deficit_input_value,
        body.surplus_pct,
        body.goal_weight_kg,
    )


def _compute(
    ctx: Context, goal: mc.GoalInput, maintenance: float, cfg: ScienceDefaults
) -> mc.Targets:
    cap = (
        cfg.rail("max_protein_g_per_kg_kidney_flag")
        if "protein_capped" in ctx.restrictions
        else None
    )
    return mc.targets(ctx.person, goal, maintenance, cfg, protein_cap_g_per_kg=cap)


def _macro_out(m: mc.Macros | CalorieTarget | DayTypeTarget) -> s.MacroTargets:
    fibre = getattr(m, "fibre_g", None)
    return s.MacroTargets(
        calories_kcal=float(m.calories_kcal),
        protein_g=float(m.protein_g),
        fat_g=float(m.fat_g),
        carbs_g=float(m.carbs_g),
        fibre_g=float(fibre) if fibre is not None else None,
    )


def _notices(
    t: mc.Targets, goal: mc.GoalInput, ctx: Context, cfg: ScienceDefaults
) -> list[RailNotice]:
    requested = {
        "rate_capped": goal.deficit_value or 0,
        "deficit_capped": goal.deficit_value or 0,
        "calorie_floor": mc.calorie_floor(ctx.person.sex, cfg),
        "surplus_capped": goal.surplus_pct or 0,
    }
    return [
        RailNotice(
            rail=n.code,
            requested=float(requested.get(n.code, 0)),
            applied=t.macros.calories_kcal if n.code == "calorie_floor" else t.rate_pct_per_week,
            message=n.message,
        )
        for n in t.notices
    ]


async def calculate(
    session: AsyncSession, user_id: UUID, body: s.CalculateRequest, cfg: ScienceDefaults
) -> s.CalculateResponse:
    ctx = await context(session, user_id, cfg, body.weight_kg)
    labelled = {
        "bmr_kcal": ctx.bmr,
        "tdee_kcal": ctx.formula_tdee,
    }

    def lv(v: float | None, name: str) -> LabelledValue | None:
        if v is None:
            return None
        return LabelledValue(
            value=round(v),
            unit="kcal/day",
            source="estimated",
            formula_name=name,
            formula_version="1",
        )

    base = {
        "bmr_kcal": lv(labelled["bmr_kcal"], "bmr"),
        "tdee_kcal": lv(labelled["tdee_kcal"], "bmr_x_activity_multiplier"),
        "disclaimer": copy.DISCLAIMER,
    }
    if reason := _withheld(ctx, body.goal_type, cfg):
        return s.CalculateResponse(
            status="withheld",
            withheld_reason=reason,
            maintenance_kcal=None,
            targets=None,
            protein_basis=None,
            effective_rate_pct_per_week=None,
            rail_notices=[],
            **base,
        )
    maintenance, source = await _maintenance(session, user_id, ctx)
    if maintenance is None or not ctx.person.weight_kg:
        raise ApiError(422, "missing_inputs", "Add these first: " + ", ".join(ctx.missing) + ".")
    goal = _goal_input(body)
    t = _compute(ctx, goal, maintenance, cfg)
    return s.CalculateResponse(
        status="ok",
        maintenance_kcal=_labelled_maintenance(maintenance, source),
        targets=_macro_out(t.macros),
        protein_basis=t.protein_basis,
        effective_rate_pct_per_week=round(t.rate_pct_per_week, 3),
        rail_notices=_notices(t, goal, ctx, cfg),
        **base,
    )


async def _week_types(
    session: AsyncSession, ctx: Context, user_id: UUID, on: date
) -> list[mc.DayType]:
    tags = await week_intensities(session, user_id, on)
    if tags is None:  # no programme: the profile's training days as moderate, the rest rest
        n = ctx.profile.training_days_per_week or 3
        tags = ["moderate"] * n + ["rest"] * (7 - n)
    return tags  # type: ignore[return-value]


async def _write_target(
    session: AsyncSession,
    user_id: UUID,
    goal: NutritionGoal,
    t: mc.Targets,
    maintenance_source: str,
    reason: str,
    effective_from: date,
    week: list[mc.DayType],
    cfg: ScienceDefaults,
) -> CalorieTarget:
    m = t.macros
    row = CalorieTarget(
        user_id=user_id,
        nutrition_goal_id=goal.id,
        calories_kcal=m.calories_kcal,
        protein_g=m.protein_g,
        fat_g=m.fat_g,
        carbs_g=m.carbs_g,
        fibre_g=m.fibre_g,
        maintenance_kcal=round(t.maintenance_kcal, 1),
        maintenance_source=maintenance_source,
        protein_basis=t.protein_basis,
        formula_name=mc.FORMULA[0],
        formula_version=mc.FORMULA[1],
        change_reason=reason,
        effective_from=effective_from,
    )
    session.add(row)
    await session.flush()
    if goal.day_type_targets:
        for day_type, dm in sorted(mc.day_type_split(m, week, cfg).items()):
            session.add(
                DayTypeTarget(
                    calorie_target_id=row.id,
                    day_type=day_type,
                    calories_kcal=dm.calories_kcal,
                    protein_g=dm.protein_g,
                    fat_g=dm.fat_g,
                    carbs_g=dm.carbs_g,
                )
            )
    return row


async def set_goal(
    session: AsyncSession, user_id: UUID, body: s.GoalRequest, cfg: ScienceDefaults
) -> s.Goal:
    ctx = await context(session, user_id, cfg)
    if reason := _withheld(ctx, body.goal_type, cfg):
        raise ApiError(422, "goal_blocked", reason)
    maintenance, source = await _maintenance(session, user_id, ctx)
    if maintenance is None or not ctx.person.weight_kg:
        raise ApiError(422, "missing_inputs", "Add these first: " + ", ".join(ctx.missing) + ".")
    today = local_today(ctx.profile.timezone)
    if not today - timedelta(days=1) <= body.starts_on <= today + timedelta(days=31):
        raise ApiError(422, "invalid_date", "A goal starts between yesterday and a month ahead.")
    goal_in = _goal_input(body)
    t = _compute(ctx, goal_in, maintenance, cfg)
    for old in (
        await session.execute(
            select(NutritionGoal).where(
                NutritionGoal.user_id == user_id, NutritionGoal.status == "active"
            )
        )
    ).scalars():
        old.status, old.ended_on = "ended", today
    await session.flush()
    use_days = (
        body.day_type_targets
        if body.day_type_targets is not None
        else mc.day_types_default(body.goal_type, ctx.profile.training_days_per_week, cfg)
    )
    notices = _notices(t, goal_in, ctx, cfg)
    goal = NutritionGoal(
        user_id=user_id,
        goal_type=body.goal_type,
        deficit_input_kind=body.deficit_input_kind,
        deficit_input_value=body.deficit_input_value,
        surplus_pct=body.surplus_pct,
        effective_rate_pct_per_week=round(t.rate_pct_per_week, 3),
        clamped_by_rail=t.clamped,
        clamp_reason=[n.model_dump() for n in notices],
        goal_weight_kg=body.goal_weight_kg,
        day_type_targets=use_days,
        starts_on=body.starts_on,
        status="active",
    )
    session.add(goal)
    await session.flush()
    week = await _week_types(session, ctx, user_id, body.starts_on)
    await _write_target(session, user_id, goal, t, source, "goal_set", body.starts_on, week, cfg)
    for habit, (low, high) in mc.habit_targets(body.goal_type, cfg).items():
        session.add(
            HabitTarget(
                user_id=user_id,
                nutrition_goal_id=goal.id,
                habit=habit,
                target_min=low,
                target_max=high,
            )
        )
    await session.commit()
    found = await current_goal(session, user_id)
    assert found is not None
    return found


async def current_goal(session: AsyncSession, user_id: UUID) -> s.Goal | None:
    goal = (
        await session.execute(
            select(NutritionGoal).where(
                NutritionGoal.user_id == user_id, NutritionGoal.status == "active"
            )
        )
    ).scalar_one_or_none()
    target = await _current_target(session, user_id)
    if goal is None or target is None:
        return None
    days = (
        await session.execute(
            select(DayTypeTarget).where(DayTypeTarget.calorie_target_id == target.id)
        )
    ).scalars()
    return s.Goal(
        id=goal.id,
        goal_type=goal.goal_type,
        status="active",
        effective_rate_pct_per_week=float(goal.effective_rate_pct_per_week)
        if goal.effective_rate_pct_per_week is not None
        else None,
        clamped_by_rail=goal.clamped_by_rail,
        rail_notices=[RailNotice.model_validate(n) for n in goal.clamp_reason],
        goal_weight_kg=float(goal.goal_weight_kg) if goal.goal_weight_kg is not None else None,
        starts_on=goal.starts_on,
        targets=_macro_out(target),
        maintenance_kcal=_labelled_maintenance(
            float(target.maintenance_kcal), target.maintenance_source
        ),
        protein_basis=target.protein_basis,
        day_type_targets=[
            s.DayTypeTarget(day_type=d.day_type, **_macro_out(d).model_dump()) for d in days
        ],
        habit_targets=await habits(session, user_id, goal.id),
    )


async def macros_for_day(
    session: AsyncSession, user_id: UUID, local_date: date
) -> tuple[s.MacroTargets, str | None] | None:
    """The day's targets: its day type's when day-type targets are on, else the base."""
    goal = (
        await session.execute(
            select(NutritionGoal).where(
                NutritionGoal.user_id == user_id, NutritionGoal.status == "active"
            )
        )
    ).scalar_one_or_none()
    target = await _current_target(session, user_id)
    if goal is None or target is None:
        return None
    day_type = None
    tags = await week_intensities(session, user_id, local_date)
    if tags is not None:
        day_type = tags[local_date.weekday()]
    if goal.day_type_targets and day_type is not None:
        row = (
            await session.execute(
                select(DayTypeTarget).where(
                    DayTypeTarget.calorie_target_id == target.id,
                    DayTypeTarget.day_type == day_type,
                )
            )
        ).scalar_one_or_none()
        if row is not None:
            out = _macro_out(row)
            out.fibre_g = float(target.fibre_g) if target.fibre_g is not None else None
            return out, day_type
    return _macro_out(target), day_type


async def week_targets(
    session: AsyncSession, user_id: UUID, week_start: date
) -> tuple[CalorieTarget, list[mc.Macros]] | None:
    target = await _current_target(session, user_id)
    if target is None:
        return None
    out = []
    for i in range(7):
        found = await macros_for_day(session, user_id, week_start + timedelta(days=i))
        assert found is not None
        m = found[0]
        out.append(mc.Macros(m.calories_kcal, m.protein_g, m.fat_g, m.carbs_g, m.fibre_g or 0.0))
    return target, out


# --- habits ---------------------------------------------------------------------------------


async def habits(
    session: AsyncSession,
    user_id: UUID,
    goal_id: UUID | None = None,
    cfg: ScienceDefaults | None = None,
) -> list[s.HabitTarget]:
    stmt = select(HabitTarget).where(HabitTarget.user_id == user_id)
    if goal_id is None:
        stmt = stmt.join(NutritionGoal, NutritionGoal.id == HabitTarget.nutrition_goal_id).where(
            NutritionGoal.status == "active"
        )
    else:
        stmt = stmt.where(HabitTarget.nutrition_goal_id == goal_id)
    rows = {
        r.habit: (float(r.target_min), float(r.target_max))
        for r in (await session.execute(stmt)).scalars()
    }
    if not rows and cfg is not None:  # no goal yet: the defaults for the profile's goal
        profile = (
            await session.execute(select(UserProfile).where(UserProfile.user_id == user_id))
        ).scalar_one()
        rows = mc.habit_targets(profile.primary_goal or "maintenance", cfg)  # type: ignore[arg-type]
    profile_tz = (
        await session.execute(select(UserProfile.timezone).where(UserProfile.user_id == user_id))
    ).scalar_one()
    today = local_today(profile_tz)
    logs = (
        await session.execute(
            select(HabitLog).where(
                HabitLog.user_id == user_id, HabitLog.local_date > today - timedelta(days=7)
            )
        )
    ).scalars()
    by_habit: dict[str, dict[date, float]] = {}
    for log in logs:
        by_habit.setdefault(log.habit, {})[log.local_date] = float(log.value)
    out = []
    for habit, (low, high) in sorted(rows.items()):
        values = by_habit.get(habit, {})
        out.append(
            s.HabitTarget(
                habit=habit,
                target_min=low,
                target_max=high,
                today=values.get(today),
                days_on_target_7d=sum(v >= low for v in values.values()),
            )
        )
    return out


async def log_habit(session: AsyncSession, user_id: UUID, body: s.HabitLogInput) -> None:
    from sqlalchemy.dialects.postgresql import insert

    tz = (
        await session.execute(select(UserProfile.timezone).where(UserProfile.user_id == user_id))
    ).scalar_one()
    if body.local_date > local_today(tz) + timedelta(days=1):
        raise ApiError(422, "date_in_future", "Habits cannot be logged for a future day.")
    if body.habit == "sleep_hours" and body.value > 24:
        raise ApiError(422, "invalid_value", "Sleep is at most 24 hours a night.")
    stmt = (
        insert(HabitLog)
        .values(
            user_id=user_id,
            local_date=body.local_date,
            habit=body.habit,
            value=body.value,
            source=body.source,
        )
        .on_conflict_do_update(
            index_elements=["user_id", "local_date", "habit"],
            set_={"value": body.value, "source": body.source},
            # an imported value never replaces what the person typed for that day (ADR 0017)
            where=(HabitLog.source == "measured") if body.source == "measured" else None,
        )
    )
    await session.execute(stmt)
    await session.commit()


# --- maintenance ----------------------------------------------------------------------------


async def evaluate_maintenance(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults
) -> MaintenanceEstimate:
    """Run the engine on the last weeks of logs and store the result (always as a row)."""
    ctx = await context(session, user_id, cfg)
    target = await _current_target(session, user_id)
    today = local_today(ctx.profile.timezone)
    since = today - timedelta(days=int(cfg.nut("maintenance_max_days")) + 21)
    days = list(
        (
            await session.execute(
                select(NutritionDay).where(
                    NutritionDay.user_id == user_id, NutritionDay.local_date >= since
                )
            )
        ).scalars()
    )
    weights = list(
        (
            await session.execute(
                select(WeightLog).where(WeightLog.user_id == user_id, WeightLog.local_date >= since)
            )
        ).scalars()
    )
    from app.modules.nutrition.logs import intake_by_day  # avoid an import cycle

    intake = await intake_by_day(session, user_id, since, today)
    sick = {w.local_date for w in weights if w.day_flag != "none"}
    inputs = mt.Inputs(
        days=[
            mt.Day(
                d.local_date,
                intake.get(d.local_date),
                d.complete_logged_day,
                d.excluded_from_maintenance or d.local_date in sick,
            )
            for d in days
        ],
        weigh_ins=[(w.local_date, float(w.weight_kg)) for w in weights],
        formula_tdee=ctx.formula_tdee or (float(target.maintenance_kcal) if target else 2000.0),
        base_maintenance=float(target.maintenance_kcal) if target else (ctx.formula_tdee or 2000.0),
        today=today,
        last_change=target.effective_from if target else None,
    )
    est = mt.estimate(inputs, cfg)
    row = MaintenanceEstimate(
        user_id=user_id,
        status=est.status,
        insufficient_reason=est.reason,
        observed_tdee_kcal=est.observed_tdee,
        formula_tdee_kcal=ctx.formula_tdee,
        blended_tdee_kcal=est.blended_tdee,
        blend_weight=est.blend_weight,
        base_maintenance_kcal=inputs.base_maintenance,
        proposed_change_pct=est.proposed_change_pct,
        window_start=est.window_start,
        window_end=est.window_end,
        data_quality={
            "complete_share": est.complete_share,
            "weigh_ins_per_week": est.weigh_ins_per_week,
            "excluded_days": est.excluded_days,
            "flags": list(est.flags),
        },
        engine_version=mt.ENGINE_VERSION,
    )
    session.add(row)
    await session.flush()
    if est.status == "proposed" and target is not None and ctx.prefs.maintenance_auto_adjust:
        await _apply(session, user_id, row, cfg, "auto_applied")
    await session.commit()
    return row


async def _apply(
    session: AsyncSession,
    user_id: UUID,
    est: MaintenanceEstimate,
    cfg: ScienceDefaults,
    status: str,
) -> None:
    target = await _current_target(session, user_id)
    goal = (
        await session.execute(
            select(NutritionGoal).where(
                NutritionGoal.user_id == user_id, NutritionGoal.status == "active"
            )
        )
    ).scalar_one_or_none()
    if target is None or goal is None or est.proposed_change_pct is None:
        raise ApiError(409, "no_active_goal", "Set a goal before applying a maintenance change.")
    ctx = await context(session, user_id, cfg)
    maintenance = float(target.maintenance_kcal) * (1 + float(est.proposed_change_pct) / 100)
    goal_in = mc.GoalInput(
        goal.goal_type,  # type: ignore[arg-type]
        goal.deficit_input_kind,  # type: ignore[arg-type]
        float(goal.deficit_input_value) if goal.deficit_input_value is not None else None,
        float(goal.surplus_pct) if goal.surplus_pct is not None else None,
        float(goal.goal_weight_kg) if goal.goal_weight_kg is not None else None,
    )
    t = _compute(ctx, goal_in, maintenance, cfg)
    today = local_today(ctx.profile.timezone)
    week = await _week_types(session, ctx, user_id, today)
    await _write_target(
        session, user_id, goal, t, "observed", "maintenance_update", today, week, cfg
    )
    est.status, est.decided_at = status, datetime.now().astimezone()


def _proposed_kcal(est: MaintenanceEstimate, target: CalorieTarget | None) -> float | None:
    if target is None or est.proposed_change_pct is None or est.status != "proposed":
        return None
    shift = float(target.maintenance_kcal) * float(est.proposed_change_pct) / 100
    return round(float(target.calories_kcal) + shift)


def maintenance_out(
    est: MaintenanceEstimate | None, target: CalorieTarget | None, cfg: ScienceDefaults
) -> s.Maintenance:
    if est is None:
        return s.Maintenance(
            id=None,
            status="insufficient_data",
            insufficient_reason=INSUFFICIENT["window_too_short"].format(
                days=int(cfg.nut("maintenance_min_days"))
            ),
            observed_tdee_kcal=None,
            formula_tdee_kcal=None,
            blended_tdee_kcal=None,
            base_maintenance_kcal=None,
            proposed_change_pct=None,
            proposed_calories_kcal=None,
            flags=[],
            window_start=None,
            window_end=None,
            complete_day_share=None,
            weigh_ins_per_week=None,
            wording=WORDING,
            engine_version=mt.ENGINE_VERSION,
        )

    def kcal(v: Decimal | None, name: str, caveat: str | None = None) -> LabelledValue | None:
        if v is None:
            return None
        return LabelledValue(
            value=round(float(v)),
            unit="kcal/day",
            source="estimated",
            formula_name=name,
            formula_version=mt.ENGINE_VERSION,
            caveat=caveat,
        )

    q = est.data_quality
    reason = None
    if est.insufficient_reason:
        reason = INSUFFICIENT[est.insufficient_reason].format(
            days=int(cfg.nut("maintenance_min_days")),
            share=round(cfg.nut("maintenance_complete_share") * 100),
            weigh_ins=int(cfg.nut("maintenance_weigh_ins_per_week")),
        )
    return s.Maintenance(
        id=est.id,
        status=est.status,
        insufficient_reason=reason,
        observed_tdee_kcal=kcal(est.observed_tdee_kcal, "observed_intake_and_weight", WORDING),
        formula_tdee_kcal=kcal(est.formula_tdee_kcal, "bmr_x_activity_multiplier"),
        blended_tdee_kcal=kcal(est.blended_tdee_kcal, "blend_observed_formula"),
        base_maintenance_kcal=float(est.base_maintenance_kcal)
        if est.base_maintenance_kcal
        else None,
        proposed_change_pct=float(est.proposed_change_pct)
        if est.proposed_change_pct is not None
        else None,
        proposed_calories_kcal=_proposed_kcal(est, target),
        flags=list(q.get("flags", [])),
        window_start=est.window_start,
        window_end=est.window_end,
        complete_day_share=q.get("complete_share"),
        weigh_ins_per_week=q.get("weigh_ins_per_week"),
        wording=WORDING,
        engine_version=est.engine_version,
    )


async def latest_maintenance(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults
) -> s.Maintenance:
    est = await latest_estimate(session, user_id, cfg)
    return maintenance_out(est, await _current_target(session, user_id), cfg)


async def latest_estimate(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults
) -> MaintenanceEstimate | None:
    """The newest estimate; a fresh one is made when the last is older than a week."""
    est = (
        await session.execute(
            select(MaintenanceEstimate)
            .where(MaintenanceEstimate.user_id == user_id)
            .order_by(MaintenanceEstimate.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    # Waiting for data is re-checked daily; a proposal or decision stands for a week.
    days = 1 if est is not None and est.status in ("insufficient_data", "no_change") else 7
    if est is None or est.created_at < datetime.now(est.created_at.tzinfo) - timedelta(days=days):
        est = await evaluate_maintenance(session, user_id, cfg)
    return est


async def decide(
    session: AsyncSession, user_id: UUID, estimate_id: UUID, decision: str, cfg: ScienceDefaults
) -> s.Maintenance:
    est = (
        await session.execute(
            select(MaintenanceEstimate)
            .where(MaintenanceEstimate.id == estimate_id, MaintenanceEstimate.user_id == user_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if est is None:
        not_found()
    if est.status != "proposed":
        raise ApiError(409, "not_proposed", "Only a proposed change can be approved or ignored.")
    if decision == "approve":
        await _apply(session, user_id, est, cfg, "approved")
    else:
        est.status, est.decided_at = "ignored", datetime.now().astimezone()
    await session.commit()
    return maintenance_out(est, await _current_target(session, user_id), cfg)
