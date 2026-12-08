"""Programmes: generate, start from the library, edit as new versions, activate, today.

Rows under a version are written once and never updated (rule 6).
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import seed
from app.common.ids import uuid7
from app.common.time import local_today, utcnow
from app.db.models import (
    PLAN_STATES,
    Equipment,
    Exercise,
    ProgramDay,
    ProgramDayExercise,
    ProgramVersion,
    ProgramWeek,
    TemplateSlot,
    TrainingProgram,
    UserEquipment,
    UserLimitation,
    UserProfile,
)
from app.deps import get_owned_or_404
from app.domain import body as body_math
from app.domain import generate, planner, screening
from app.domain.planner import Athlete, Day, ExerciseInfo, Slot, Week
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError, not_found
from app.modules.exercises import repo as exercise_repo
from app.modules.exercises import service as exercise_service
from app.modules.nutrition import service as nutrition
from app.modules.profiles import service as profiles
from app.modules.programs import schemas as out
from app.modules.progression import service as progression

PLANNER_VERSION = "rules-1"
CATEGORIES = tuple(seed.programmes()["categories"])
GOAL_CATEGORY = {
    "fat_loss": "fat_loss",
    "muscle_gain": "hypertrophy",
    "recomposition": "hypertrophy",
    "maintenance": "general_fitness",
    "athletic_performance": "athletic",
}


def _library_id(key: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"forge:library:{key}")


# --- Who the plan is for ---------------------------------------------------------------


async def athlete_for(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, experience: str | None = None
) -> tuple[Athlete, UserProfile]:
    profile = (
        await session.execute(select(UserProfile).where(UserProfile.user_id == user_id))
    ).scalar_one()
    if profile.experience_level is None:
        raise ApiError(409, "onboarding_required", "Finish your profile first.")
    equipment = await session.execute(
        select(Equipment.slug)
        .join(UserEquipment, UserEquipment.equipment_id == Equipment.id)
        .where(UserEquipment.user_id == user_id, UserEquipment.state.in_(PLAN_STATES))
    )
    limitations = set(
        (
            await session.execute(
                select(UserLimitation.limitation_tag).where(
                    UserLimitation.user_id == user_id, UserLimitation.active.is_(True)
                )
            )
        ).scalars()
    )
    # A very high BMI counts as a joint-load flag (science spec §4.2). Threshold: WHO obese.
    weight = await nutrition.latest_weight(session, user_id)
    if weight and profile.height_cm:
        bmi = body_math.bmi(float(weight.weight_kg), float(profile.height_cm))
        if bmi >= cfg.assessment_number("bmi_who_obese_from"):
            limitations.add("high_impact")
    restricted = screening.restrictions(await profiles.current_flags(session, user_id))
    return (
        Athlete(
            equipment=frozenset(equipment.scalars()),
            experience=experience or profile.experience_level,
            training_age_months=profile.training_age_months or 0,
            limitations=frozenset(limitations),
            low_intensity_only="low_intensity_only" in restricted,
        ),
        profile,
    )


# --- Storing and reading versions ------------------------------------------------------


async def _save_version(
    session: AsyncSession,
    program: TrainingProgram,
    weeks: Sequence[Week],
    cfg: ScienceDefaults,
    *,
    created_by: str,
    inputs: dict[str, object] | None = None,
) -> None:
    latest = await session.scalar(
        select(func.max(ProgramVersion.version_number)).where(
            ProgramVersion.program_id == program.id
        )
    )
    version = ProgramVersion(
        id=uuid7(),
        program_id=program.id,
        version_number=(latest or 0) + 1,
        created_by=created_by,
        planner_version=PLANNER_VERSION if created_by == "planner" else None,
        generation_inputs=inputs,
    )
    session.add(version)
    await session.flush()
    # Flushed level by level: parents must exist before their children.
    week_rows = [
        ProgramWeek(
            id=uuid7(),
            program_version_id=version.id,
            week_number=w.number,
            phase_name=w.phase,
            volume_multiplier=w.volume_multiplier,
            intensity_band=w.band,
            focus=w.focus,
            is_planned_deload=w.deload,
            notes=w.notes,
        )
        for w in weeks
    ]
    session.add_all(week_rows)
    await session.flush()
    days = [
        (
            ProgramDay(
                id=uuid7(),
                program_week_id=row.id,
                day_index=d.day_index,
                intensity_tag=d.intensity,
                title=d.title,
                optional=d.optional,
                estimated_duration_min=planner.estimate_minutes(d, cfg) or None,
            ),
            d,
        )
        for row, week in zip(week_rows, weeks, strict=True)
        for d in week.days
    ]
    session.add_all(row for row, _ in days)
    await session.flush()
    slots = [
        (
            TemplateSlot(
                id=uuid7(),
                program_day_id=row.id,
                position=position,
                intent=s.intent,
                category=s.category,
                allowed_pattern_slugs=list(s.patterns),
                logging_modality=s.modality,
                prescription=dict(s.prescription),
                quality_over_fatigue=s.quality,
            ),
            s,
        )
        for row, day in days
        for position, s in enumerate(day.slots)
    ]
    session.add_all(row for row, _ in slots)
    await session.flush()
    session.add_all(
        ProgramDayExercise(
            template_slot_id=row.id,
            exercise_id=UUID(s.exercise_id),
            resolution_reason=s.reason,
            is_fallback=s.fallback,
        )
        for row, s in slots
        if s.exercise_id
    )


async def _versions(session: AsyncSession, program_id: UUID) -> list[ProgramVersion]:
    result = await session.execute(
        select(ProgramVersion)
        .where(ProgramVersion.program_id == program_id)
        .order_by(ProgramVersion.version_number)
    )
    return list(result.scalars())


async def _version_out(
    session: AsyncSession, user_id: UUID, version: ProgramVersion
) -> out.ProgramVersion:
    weeks = list(
        (
            await session.execute(
                select(ProgramWeek)
                .where(ProgramWeek.program_version_id == version.id)
                .order_by(ProgramWeek.week_number)
            )
        ).scalars()
    )
    days = list(
        (
            await session.execute(
                select(ProgramDay)
                .where(ProgramDay.program_week_id.in_([w.id for w in weeks]))
                .order_by(ProgramDay.day_index)
            )
        ).scalars()
    )
    slots = list(
        (
            await session.execute(
                select(TemplateSlot, ProgramDayExercise)
                .outerjoin(
                    ProgramDayExercise, ProgramDayExercise.template_slot_id == TemplateSlot.id
                )
                .where(TemplateSlot.program_day_id.in_([d.id for d in days]))
                .order_by(TemplateSlot.position)
            )
        ).all()
    )
    ids = {chosen.exercise_id for _, chosen in slots if chosen}
    # Includes exercises since deleted: history must still name them.
    rows = []
    if ids:
        rows = list((await session.execute(select(Exercise).where(Exercise.id.in_(ids)))).scalars())
    named = {s.id: s for s in await exercise_service.summaries(session, user_id, rows)}

    def slot_out(row: TemplateSlot, chosen: ProgramDayExercise | None) -> out.Slot:
        return out.Slot(
            id=row.id,
            position=row.position,
            intent=row.intent,
            category=row.category,
            allowed_patterns=row.allowed_pattern_slugs,
            logging_modality=row.logging_modality,
            quality_over_fatigue=row.quality_over_fatigue,
            prescription=out.Prescription.model_validate(row.prescription),
            resolved_exercise=named.get(chosen.exercise_id) if chosen else None,
            is_fallback=chosen.is_fallback if chosen else False,
            resolution_reason=chosen.resolution_reason if chosen else None,
        )

    return out.ProgramVersion(
        id=version.id,
        version_number=version.version_number,
        created_by=version.created_by,
        created_at=version.created_at,
        weeks=[
            out.ProgramWeek(
                id=w.id,
                week_number=w.week_number,
                phase_name=w.phase_name,
                volume_multiplier=float(w.volume_multiplier),
                intensity_band=w.intensity_band,
                focus=w.focus,
                is_planned_deload=w.is_planned_deload,
                notes=w.notes,
                days=[
                    out.ProgramDay(
                        id=d.id,
                        day_index=d.day_index,
                        title=d.title,
                        intensity_tag=d.intensity_tag,
                        optional=d.optional,
                        estimated_duration_min=d.estimated_duration_min,
                        slots=[slot_out(s, c) for s, c in slots if s.program_day_id == d.id],
                    )
                    for d in days
                    if d.program_week_id == w.id
                ],
            )
            for w in weeks
        ],
    )


def _domain_weeks(version: out.ProgramVersion) -> list[Week]:
    """A stored version as planner objects, for the safety and spacing checks."""
    return [
        Week(
            w.week_number,
            w.phase_name,
            tuple(
                Day(
                    d.day_index,
                    d.title,
                    d.intensity_tag,
                    d.optional,
                    tuple(
                        Slot(
                            intent=s.intent,
                            category=s.category,
                            patterns=tuple(s.allowed_patterns),
                            modality=s.logging_modality,
                            scheme="",
                            quality=s.quality_over_fatigue,
                            prescription=s.prescription.model_dump(exclude_none=True),
                            exercise_id=str(s.resolved_exercise.id)
                            if s.resolved_exercise
                            else None,
                        )
                        for s in d.slots
                    ),
                )
                for d in w.days
            ),
        )
        for w in version.weeks
    ]


def _summary(program: TrainingProgram, version: out.ProgramVersion) -> out.ProgramSummary:
    first = version.weeks[0]
    return out.ProgramSummary(
        id=program.id,
        name=program.name,
        category=program.category,
        status=program.status,
        duration_weeks=len(version.weeks),
        days_per_week=sum(d.intensity_tag != "rest" for d in first.days),
        current_version_number=version.version_number,
        is_library=False,
    )


async def _program_out(
    session: AsyncSession, user_id: UUID, program: TrainingProgram
) -> out.Program:
    version = await _version_out(session, user_id, (await _versions(session, program.id))[-1])
    return out.Program(
        **_summary(program, version).model_dump(),
        current_version=version,
        attribution=seed.catalogue()["data_source"]["attribution_text"]
        if program.library_key
        else None,
    )


async def _owned(session: AsyncSession, user_id: UUID, program_id: UUID) -> TrainingProgram:
    return await get_owned_or_404(session, TrainingProgram, program_id, user_id)


# --- Use cases -------------------------------------------------------------------------


async def list_programs(
    session: AsyncSession, user_id: UUID, cursor: str | None, limit: int
) -> tuple[list[out.ProgramSummary], str | None]:
    stmt = select(TrainingProgram).where(
        TrainingProgram.user_id == user_id, TrainingProgram.deleted_at.is_(None)
    )
    if cursor:
        try:
            stmt = stmt.where(TrainingProgram.id < UUID(cursor))
        except ValueError:
            raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None
    # UUIDv7 ids are time ordered, so newest first needs no second column.
    rows = list(
        (await session.execute(stmt.order_by(TrainingProgram.id.desc()).limit(limit + 1))).scalars()
    )
    items = []
    for program in rows[:limit]:
        version = (await _versions(session, program.id))[-1]
        items.append(_summary(program, await _version_out(session, user_id, version)))
    return items, str(rows[limit - 1].id) if len(rows) > limit else None


async def get(session: AsyncSession, user_id: UUID, program_id: UUID) -> out.Program:
    return await _program_out(session, user_id, await _owned(session, user_id, program_id))


async def list_versions(
    session: AsyncSession, user_id: UUID, program_id: UUID
) -> list[out.ProgramVersion]:
    program = await _owned(session, user_id, program_id)
    return [await _version_out(session, user_id, v) for v in await _versions(session, program.id)]


async def get_version(
    session: AsyncSession, user_id: UUID, program_id: UUID, version_id: UUID
) -> out.ProgramVersion:
    program = await _owned(session, user_id, program_id)
    version = await session.get(ProgramVersion, version_id)
    if version is None or version.program_id != program.id:
        not_found()
    return await _version_out(session, user_id, version)


def _refuse(message: str, code: str = "unsafe_prescription") -> ApiError:
    return ApiError(422, code, message)


async def _from_input(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, body: out.ProgramWrite
) -> list[Week]:
    """A user-written programme, held to the same safety rules as a generated one."""
    if body.category not in CATEGORIES:
        raise _refuse(f"Category must be one of: {', '.join(CATEGORIES)}.", "unknown_category")
    if len({w.week_number for w in body.weeks}) != len(body.weeks):
        raise _refuse("Week numbers must be unique.", "invalid_programme")
    athlete, _ = await athlete_for(session, user_id, cfg)
    exercises = await exercise_repo.planner_exercises(session, user_id)
    by_id = {e.id: e for e in exercises}
    heavy_floor = cfg.rail("min_rir_heavy_barbell_without_spotter")
    weeks: list[Week] = []
    for week in sorted(body.weeks, key=lambda w: w.week_number):
        if len({d.day_index for d in week.days}) != len(week.days):
            raise _refuse("A week can list each day once.", "invalid_programme")
        used: set[str] = set()
        days: list[Day] = []
        for day in week.days:
            slots: list[Slot] = []
            for item in day.slots:
                prescription = item.prescription.model_dump(exclude_none=True)
                quality = item.category == "speed_power" or (
                    item.category == "strength"
                    and "rir_target" not in prescription
                    and prescription.get("rep_max", 99) <= 5
                )
                if item.category == "speed_power" and "rir_target" in prescription:
                    raise _refuse("Speed and power work has no RIR or failure target.")
                slot = Slot(
                    intent=item.intent,
                    category=item.category,
                    patterns=tuple(item.allowed_patterns),
                    modality=item.logging_modality,
                    scheme="",
                    quality=quality,
                    prescription=prescription,
                )
                if item.exercise_id:
                    exercise = by_id.get(str(item.exercise_id))
                    if exercise is None:
                        raise _refuse("Unknown exercise.", "unknown_exercise")
                    reason = planner.blocked(exercise, replace(athlete, experience="advanced"), cfg)
                    if reason:
                        raise _refuse(f"{exercise.name} cannot be used: {reason}.")
                else:
                    exercise, why = planner.choose(slot, exercises, athlete, cfg, used)
                    slot = replace(slot, reason=why, fallback=bool(exercise and why))
                if exercise:
                    rir = prescription.get("rir_target")
                    if exercise.heavy_barbell and rir is not None and rir < heavy_floor:
                        raise _refuse(
                            f"Heavy barbell lifts keep at least {heavy_floor:g} rep in reserve."
                        )
                    slot = replace(slot, exercise_id=exercise.id)
                slots.append(slot)
            days.append(
                Day(day.day_index, day.title, day.intensity_tag, day.optional, tuple(slots))
            )
        weeks.append(
            Week(
                week.week_number,
                week.phase_name,
                seed.with_rest_days(days),
                volume_multiplier=week.volume_multiplier,
                band=week.intensity_band,
                focus=week.focus,
                deload=week.is_planned_deload,
                notes=week.notes,
            )
        )
    _check_low_intensity(athlete, weeks, by_id, cfg)
    return weeks


def _check_low_intensity(
    athlete: Athlete,
    weeks: Sequence[Week],
    by_id: dict[str, ExerciseInfo],
    cfg: ScienceDefaults,
) -> None:
    if athlete.low_intensity_only:
        problems = planner.low_intensity_problems(weeks, by_id, cfg)
        if problems:
            raise ApiError(
                422,
                "low_intensity_only",
                f"Until a doctor has cleared you, plans can't include {', '.join(problems)}.",
                {"problems": problems},
            )


async def create(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, body: out.ProgramWrite
) -> out.Program:
    weeks = await _from_input(session, user_id, cfg, body)
    program = TrainingProgram(
        id=uuid7(), user_id=user_id, name=body.name, category=body.category, status="draft"
    )
    session.add(program)
    await session.flush()
    await _save_version(session, program, weeks, cfg, created_by="user")
    await session.commit()
    return await _program_out(session, user_id, program)


async def edit(
    session: AsyncSession,
    user_id: UUID,
    cfg: ScienceDefaults,
    program_id: UUID,
    body: out.ProgramWrite,
) -> out.Program:
    program = await _owned(session, user_id, program_id)
    weeks = await _from_input(session, user_id, cfg, body)
    program.name = body.name
    program.category = body.category
    program.updated_at = utcnow()
    await _save_version(session, program, weeks, cfg, created_by="user")
    await session.commit()
    return await _program_out(session, user_id, program)


async def archive(session: AsyncSession, user_id: UUID, program_id: UUID) -> None:
    program = await _owned(session, user_id, program_id)
    program.status = "archived"
    program.deleted_at = utcnow()
    await session.commit()


async def activate(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, program_id: UUID
) -> out.Program:
    program = await _owned(session, user_id, program_id)
    athlete, profile = await athlete_for(session, user_id, cfg)
    version = await _version_out(session, user_id, (await _versions(session, program.id))[-1])
    exercises = await exercise_repo.planner_exercises(session, user_id)
    _check_low_intensity(athlete, _domain_weeks(version), {e.id: e for e in exercises}, cfg)
    await session.execute(
        update(TrainingProgram)
        .where(TrainingProgram.user_id == user_id, TrainingProgram.status == "active")
        .values(status="draft", activated_on=None)
    )
    program.status = "active"
    program.activated_on = local_today(profile.timezone)
    await session.commit()
    return await _program_out(session, user_id, program)


async def _library_or_503(session: AsyncSession, user_id: UUID) -> list[ExerciseInfo]:
    exercises = await exercise_repo.planner_exercises(session, user_id)
    if not any(e.auto for e in exercises):
        raise ApiError(
            409,
            "library_unavailable",
            "The exercise library has no reviewed content yet, so no plan can be built.",
        )
    return exercises


async def generate_program(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, body: out.GenerateRequest
) -> out.GenerateResponse:
    athlete, _ = await athlete_for(session, user_id, cfg, body.experience_level)
    exercises = await _library_or_503(session, user_id)
    adjustments: list[str] = []
    category = body.category or GOAL_CATEGORY.get(body.goal, body.goal)
    if category not in CATEGORIES:
        raise _refuse(f"Category must be one of: {', '.join(CATEGORIES)}.", "unknown_category")
    restricted = screening.restrictions(await profiles.current_flags(session, user_id))
    if category == "fat_loss" and "no_weight_loss_goal" in restricted:
        category = "general_fitness"
        adjustments.append("Built a general fitness plan instead of a weight-loss one.")

    content = seed.programmes()
    spec = content["categories"][category]
    days = planner.allowed_days(body.days_per_week, athlete.experience, cfg)
    if days < body.days_per_week:
        adjustments.append(
            f"{days} training days instead of {body.days_per_week}: "
            f"that is the limit for {athlete.experience} lifters."
        )
    split = content["splits"][days]
    keys = [spec["all_days"]] * days if "all_days" in spec else split["days"]
    base: list[Day] = []
    for position, (key, weekday) in enumerate(zip(keys, split["weekdays"], strict=True)):
        template = content["days"][key]
        mobility = category == "mobility"
        # Alternating heavy and moderate keeps hard days apart (§4.2); beginners stay moderate.
        heavy = position % 2 == 0 and athlete.experience != "beginner"
        slot_keys = ([] if mobility else spec.get("prepend", [])) + template["slots"]
        base.append(
            Day(
                weekday,
                template["title"],
                "easy" if mobility else "heavy" if heavy else "moderate",
                slots=tuple(seed.slot(k, spec["main_scheme"]) for k in slot_keys),
            )
        )
    free = [i for i in range(7) if i not in split["weekdays"]]
    for weekday in free[: min(spec.get("easy_cardio_days", 0), max(0, len(free) - 1))]:
        template = content["days"]["easy_cardio"]
        base.append(
            Day(
                weekday,
                template["title"],
                "easy",
                True,
                tuple(seed.slot(k) for k in template["slots"]),
            )
        )

    plan = generate.build(
        base_days=seed.with_rest_days(base),
        weeks=body.duration_weeks,
        days_per_week=days,
        session_minutes=body.session_duration_min,
        athlete=athlete,
        exercises=exercises,
        cfg=cfg,
    )
    program = TrainingProgram(
        id=uuid7(),
        user_id=user_id,
        name=f"{spec['name']}, {days} days",
        category=category,
        status="draft",
    )
    session.add(program)
    await session.flush()
    await _save_version(
        session, program, plan.weeks, cfg, created_by="planner", inputs=body.model_dump()
    )
    await session.commit()
    return out.GenerateResponse(
        program=await _program_out(session, user_id, program),
        planner_version=PLANNER_VERSION,
        adjustments=adjustments + list(plan.adjustments),
    )


def list_library() -> list[out.ProgramSummary]:
    return [
        out.ProgramSummary(
            id=_library_id(key),
            name=block["name"],
            category=block["category"],
            status="draft",
            duration_weeks=len(block["weeks"]),
            days_per_week=sum(d.intensity != "rest" for d in seed.library_weeks(key)[0].days),
            current_version_number=1,
            is_library=True,
        )
        for key, block in seed.programmes()["library"].items()
    ]


def _within_day_cap(week: Week, cap: int) -> Week:
    """Turn surplus training days into rest, optional play first, then the lightest."""
    training = [d for d in week.days if d.intensity != "rest"]
    surplus = len(training) - cap
    if surplus <= 0:
        return week
    order = sorted(training, key=lambda d: (not d.optional, d.intensity == "heavy", -d.day_index))
    dropped = {d.day_index for d in order[:surplus]}
    days = tuple(
        Day(d.day_index, "Rest", "rest") if d.day_index in dropped else d for d in week.days
    )
    note = f"Reduced to {cap} days for your experience level."
    return replace(week, days=days, notes=note)


async def start_library(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, library_id: UUID
) -> out.Program:
    blocks = seed.programmes()["library"]
    key = next((k for k in blocks if _library_id(k) == library_id), None)
    if key is None:
        not_found()
    athlete, _ = await athlete_for(session, user_id, cfg)
    exercises = await _library_or_503(session, user_id)
    cap = planner.allowed_days(7, athlete.experience, cfg)
    weeks: list[Week] = []
    for week in seed.library_weeks(key):
        week = _within_day_cap(week, cap) if athlete.experience == "beginner" else week
        filled, _notes = planner.fill_week(week, exercises, athlete, cfg)
        if week.deload:
            filled = planner.deload(filled, cfg.training_number("deload_volume_multiplier"))
        weeks.append(filled)
    program = TrainingProgram(
        id=uuid7(),
        user_id=user_id,
        library_key=key,
        name=blocks[key]["name"],
        category=blocks[key]["category"],
        status="draft",
    )
    session.add(program)
    await session.flush()
    await _save_version(session, program, weeks, cfg, created_by="planner")
    await session.commit()
    return await _program_out(session, user_id, program)


async def today(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, local_date: date
) -> tuple[out.ProgramDay | None, int | None, str | None, list[str], str]:
    """(day, week number, phase, flags, kind) for the active programme."""
    program = (
        await session.execute(
            select(TrainingProgram).where(
                TrainingProgram.user_id == user_id,
                TrainingProgram.status == "active",
                TrainingProgram.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if program is None or program.activated_on is None:
        return None, None, None, [], "no_active_program"
    version = await _version_out(session, user_id, (await _versions(session, program.id))[-1])
    start = program.activated_on - timedelta(days=program.activated_on.weekday())
    index = max(0, (local_date - start).days // 7)
    if index >= len(version.weeks):
        return None, None, None, ["Your programme has finished."], "no_active_program"
    week = version.weeks[index]
    athlete, _ = await athlete_for(session, user_id, cfg)
    exercises = await exercise_repo.planner_exercises(session, user_id)
    # A health flag raised after activation must still stop an intense plan.
    if athlete.low_intensity_only and planner.low_intensity_problems(
        _domain_weeks(version), {e.id: e for e in exercises}, cfg
    ):
        flag = (
            "Your health check limits you to low intensity, so this plan is paused. "
            "Generate a new one."
        )
        return None, week.week_number, week.phase_name, [flag], "rest"
    day = next((d for d in week.days if d.day_index == local_date.weekday()), None)
    if day is None:
        return None, week.week_number, week.phase_name, [], "rest"
    flags = planner.week_flags(_domain_weeks(version)[index], cfg).get(day.day_index, [])
    kind = {"rest": "rest", "play": "play"}.get(day.intensity_tag, "training")
    if kind == "training" and (
        await progression.readiness_today(session, user_id, local_date, cfg) == "poor"
    ):  # the same change workouts.start applies, shown before Start
        for slot in day.slots:
            raw = slot.prescription.model_dump(exclude_none=True)
            slot.prescription = out.Prescription.model_validate(
                progression.adjusted(raw, "poor", cfg)
            )
        flags = [*flags, "Readiness is low today, so sets are trimmed and effort is easier."]
    return day, week.week_number, week.phase_name, flags, kind


async def week_intensities(
    session: AsyncSession, user_id: UUID, local_date: date
) -> list[str] | None:
    """Intensity tag for each weekday (Mon-Sun) of the active programme week containing the
    date; days without a session are rest. None when no programme is running that week."""
    program = (
        await session.execute(
            select(TrainingProgram).where(
                TrainingProgram.user_id == user_id,
                TrainingProgram.status == "active",
                TrainingProgram.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if program is None or program.activated_on is None:
        return None
    version = await _version_out(session, user_id, (await _versions(session, program.id))[-1])
    start = program.activated_on - timedelta(days=program.activated_on.weekday())
    index = max(0, (local_date - start).days // 7)
    if index >= len(version.weeks):
        return None
    tags = {d.day_index: d.intensity_tag for d in version.weeks[index].days}
    return [tags.get(i, "rest") for i in range(7)]
