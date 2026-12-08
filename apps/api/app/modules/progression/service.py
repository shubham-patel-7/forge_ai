"""Progression, personal records, analytics and readiness (build plan §5.4, ADR 0014).

Every number comes from `domain/progression.py`; this module only gathers history and stores
results. Recommendations and records are written once, when a workout is completed, and never
changed afterwards (rule 6). Warm-up sets never reach the engine (science spec §4).
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Exercise,
    ExerciseSession,
    PersonalRecord,
    ProgramDay,
    ProgramVersion,
    ProgramWeek,
    ProgressionHistory,
    RecoveryLog,
    SetLog,
    TrainingProgram,
    UserProfile,
    WorkoutSession,
)
from app.domain import progression as pg
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError, not_found
from app.modules.exercises import repo as exercise_repo

# --- turning rows into engine inputs ----------------------------------------------------------


def target(prescription: dict[str, Any]) -> pg.Target:
    keys = ("sets", "rep_min", "rep_max", "rir_target", "duration_s", "distance_m", "contacts")
    return pg.Target(**{k: prescription.get(k) for k in keys})


def logged(row: SetLog) -> pg.LoggedSet:
    metrics = row.metrics or {}
    return pg.LoggedSet(
        set_type=row.set_type,
        status=row.status,
        reps=row.reps,
        load_kg=float(row.load_kg) if row.load_kg is not None else None,
        rir=float(row.rir) if row.rir is not None else None,
        duration_s=row.duration_s,
        distance_m=float(row.distance_m) if row.distance_m is not None else None,
        time_s=metrics.get("time_s"),
        contacts=metrics.get("contacts"),
        height_cm=metrics.get("height_cm"),
        avg_hr=metrics.get("avg_hr"),
        assist_kg=metrics.get("assist_kg"),
        pain=row.pain_flag,
    )


async def lifts(
    session: AsyncSession, user_id: UUID, ids: Iterable[UUID]
) -> dict[UUID, tuple[pg.Lift, str]]:
    """Engine view of each exercise, and its name. Quality is set per session by the caller."""
    rows = await exercise_repo.visible_rows(session, user_id, list(ids))
    found = await exercise_repo.details(session, [r.id for r in rows], user_id)
    return {
        r.id: (
            pg.Lift(
                modality=r.logging_modality,
                pattern=(found[r.id].patterns or [""])[0],
                uses_dumbbells="dumbbell" in found[r.id].equipment_slugs,
            ),
            r.name,
        )
        for r in rows
    }


async def _readiness_by_day(
    session: AsyncSession, user_id: UUID, days: Iterable[date], cfg: ScienceDefaults
) -> dict[date, str]:
    rows = (
        await session.execute(
            select(RecoveryLog).where(
                RecoveryLog.user_id == user_id, RecoveryLog.local_date.in_(list(set(days)))
            )
        )
    ).scalars()
    return {r.local_date: state_of(r, cfg) for r in rows}


def state_of(row: RecoveryLog | None, cfg: ScienceDefaults) -> str:
    if row is None:
        return "unknown"
    sleep = float(row.sleep_hours) if row.sleep_hours is not None else None
    return pg.readiness(sleep, row.sleep_quality, row.fatigue, cfg)


async def history(
    session: AsyncSession,
    user_id: UUID,
    exercise_id: UUID,
    cfg: ScienceDefaults,
    upto: WorkoutSession | None = None,
) -> list[pg.Outing]:
    """Completed sessions of one performed exercise, oldest first (up to `upto` if given)."""
    stmt = (
        select(ExerciseSession, WorkoutSession)
        .join(WorkoutSession, WorkoutSession.id == ExerciseSession.workout_session_id)
        .where(
            ExerciseSession.user_id == user_id,
            ExerciseSession.performed_exercise_id == exercise_id,
            WorkoutSession.status == "completed",
        )
        .order_by(WorkoutSession.local_date, WorkoutSession.started_at)
    )
    if upto is not None:
        stmt = stmt.where(WorkoutSession.started_at <= upto.started_at)
    pairs = (await session.execute(stmt)).all()
    if not pairs:
        return []
    sets: dict[UUID, list[SetLog]] = defaultdict(list)
    for row in (
        await session.execute(
            select(SetLog)
            .where(
                SetLog.exercise_session_id.in_([e.id for e, _ in pairs]),
                SetLog.deleted_at.is_(None),
            )
            .order_by(SetLog.set_index)
        )
    ).scalars():
        sets[row.exercise_session_id].append(row)
    ready = await _readiness_by_day(session, user_id, [w.local_date for _, w in pairs], cfg)
    return [
        pg.Outing(
            local_date=w.local_date,
            target=target(e.prescription_snapshot),
            sets=tuple(logged(s) for s in sets[e.id]),
            pain=e.pain_flag,
            skipped=e.skipped,
            readiness=ready.get(w.local_date, "unknown"),
        )
        for e, w in pairs
    ]


async def _experience(session: AsyncSession, user_id: UUID) -> str:
    level = await session.scalar(
        select(UserProfile.experience_level).where(UserProfile.user_id == user_id)
    )
    return level or "beginner"


async def _next_week_is_deload(session: AsyncSession, workout: WorkoutSession) -> bool:
    snapshot = workout.week_modifiers_snapshot or {}
    if workout.program_version_id is None or "week_number" not in snapshot:
        return False
    found = await session.scalar(
        select(ProgramWeek.is_planned_deload).where(
            ProgramWeek.program_version_id == workout.program_version_id,
            ProgramWeek.week_number == snapshot["week_number"] + 1,
        )
    )
    return bool(found)


def evidence_out(rec: pg.Recommendation) -> list[dict[str, Any]]:
    return [{"name": k, "value": v} for k, v in rec.evidence]


# --- after a workout --------------------------------------------------------------------------


async def after_workout(
    session: AsyncSession, user_id: UUID, workout: WorkoutSession, cfg: ScienceDefaults
) -> None:
    """Store next-session recommendations and new records. Safe to run twice."""
    exercises = list(
        (
            await session.execute(
                select(ExerciseSession).where(ExerciseSession.workout_session_id == workout.id)
            )
        ).scalars()
    )
    if not exercises:
        return
    found = await lifts(session, user_id, {e.performed_exercise_id for e in exercises})
    level = await _experience(session, user_id)
    deload = await _next_week_is_deload(session, workout)
    for ex in exercises:
        if ex.skipped or ex.performed_exercise_id not in found:
            continue
        base, _ = found[ex.performed_exercise_id]
        lift = pg.Lift(base.modality, base.pattern, base.uses_dumbbells, ex.quality_over_fatigue)
        past = await history(session, user_id, ex.performed_exercise_id, cfg, upto=workout)
        rec = pg.recommend(lift, past, pg.Context(level, next_deload=deload), cfg)
        await session.execute(
            insert(ProgressionHistory)
            .values(
                user_id=user_id,
                exercise_id=ex.performed_exercise_id,
                exercise_session_id=ex.id,
                action=rec.action,
                new_load_kg=rec.new_load_kg,
                new_reps=rec.new_reps,
                new_sets=rec.new_sets,
                new_duration_s=rec.new_duration_s,
                reason_code=rec.reason_code,
                evidence=evidence_out(rec),
                confidence=rec.confidence,
                method=rec.method,
                engine_version=pg.ENGINE_VERSION,
            )
            .on_conflict_do_nothing(constraint="uq_progression_history_exercise_session")
        )
        await _store_records(session, user_id, ex, lift, workout.local_date, cfg)


async def _store_records(
    session: AsyncSession,
    user_id: UUID,
    ex: ExerciseSession,
    lift: pg.Lift,
    day: date,
    cfg: ScienceDefaults,
) -> None:
    rows = list(
        (
            await session.execute(
                select(SetLog)
                .where(SetLog.exercise_session_id == ex.id, SetLog.deleted_at.is_(None))
                .order_by(SetLog.set_index)
            )
        ).scalars()
    )
    best = await _bests(session, user_id, ex.performed_exercise_id, before=ex.id)
    for record in pg.records(lift, [logged(r) for r in rows], best, cfg):
        e1rm = record.record_type == "e1rm"
        await session.execute(
            insert(PersonalRecord)
            .values(
                user_id=user_id,
                exercise_id=ex.performed_exercise_id,
                exercise_session_id=ex.id,
                set_log_id=rows[record.set_index].id,
                record_type=record.record_type,
                value=record.value,
                distance_m=record.distance_m,
                formula_name=pg.E1RM_FORMULA[0] if e1rm else None,
                formula_version=pg.E1RM_FORMULA[1] if e1rm else None,
                confidence=record.confidence,
                achieved_on=day,
            )
            .on_conflict_do_nothing(constraint="uq_personal_records_set_type")
        )


async def _bests(
    session: AsyncSession, user_id: UUID, exercise_id: UUID, before: UUID | None = None
) -> dict[str, float]:
    stmt = select(PersonalRecord).where(
        PersonalRecord.user_id == user_id, PersonalRecord.exercise_id == exercise_id
    )
    if before is not None:
        stmt = stmt.where(PersonalRecord.exercise_session_id != before)
    best: dict[str, float] = {}
    for r in (await session.execute(stmt)).scalars():
        distance = float(r.distance_m) if r.distance_m is not None else None
        key, value = pg.record_key(r.record_type, distance), float(r.value)
        lower = r.record_type == "time_at_distance"
        if key not in best or (value < best[key] if lower else value > best[key]):
            best[key] = value
    return best


# --- reading ---------------------------------------------------------------------------------


async def latest(
    session: AsyncSession, user_id: UUID, exercise_ids: Sequence[UUID]
) -> dict[UUID, ProgressionHistory]:
    """The newest stored recommendation for each exercise."""
    newest = (
        select(
            ProgressionHistory.exercise_id,
            func.max(ProgressionHistory.created_at).label("at"),
        )
        .where(
            ProgressionHistory.user_id == user_id,
            ProgressionHistory.exercise_id.in_(list(exercise_ids)),
        )
        .group_by(ProgressionHistory.exercise_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(ProgressionHistory)
            .join(
                newest,
                and_(
                    ProgressionHistory.exercise_id == newest.c.exercise_id,
                    ProgressionHistory.created_at == newest.c.at,
                ),
            )
            .where(ProgressionHistory.user_id == user_id)
        )
    ).scalars()
    return {r.exercise_id: r for r in rows}


def explain(row: ProgressionHistory) -> str:
    rec = pg.Recommendation(
        action=row.action,
        reason_code=row.reason_code,
        method=row.method,
        confidence=row.confidence,
        new_load_kg=float(row.new_load_kg) if row.new_load_kg is not None else None,
        new_reps=row.new_reps,
        new_sets=row.new_sets,
        new_duration_s=row.new_duration_s,
        evidence=tuple((e["name"], e["value"]) for e in row.evidence),
    )
    return pg.explain(rec)


async def visible_exercise_or_404(
    session: AsyncSession, user_id: UUID, exercise_id: UUID
) -> Exercise:
    rows = await exercise_repo.visible_rows(session, user_id, [exercise_id])
    if not rows:
        not_found()
    return rows[0]


async def owned_workout_or_404(
    session: AsyncSession, user_id: UUID, workout_session_id: UUID
) -> WorkoutSession:
    row = await session.get(WorkoutSession, workout_session_id)
    if row is None or row.user_id != user_id:
        not_found()
    return row


# --- analytics -------------------------------------------------------------------------------


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


async def _completed_since(
    session: AsyncSession, user_id: UUID, since: date
) -> list[WorkoutSession]:
    return list(
        (
            await session.execute(
                select(WorkoutSession)
                .where(
                    WorkoutSession.user_id == user_id,
                    WorkoutSession.status == "completed",
                    WorkoutSession.local_date >= since,
                )
                .order_by(WorkoutSession.local_date)
            )
        ).scalars()
    )


async def strength_points(
    session: AsyncSession, user_id: UUID, exercise_id: UUID, since: date, cfg: ScienceDefaults
) -> list[tuple[date, float]]:
    """Best high-confidence e1RM per training day."""
    rows = (
        await session.execute(
            select(SetLog, WorkoutSession.local_date)
            .join(ExerciseSession, ExerciseSession.id == SetLog.exercise_session_id)
            .join(WorkoutSession, WorkoutSession.id == ExerciseSession.workout_session_id)
            .where(
                SetLog.user_id == user_id,
                SetLog.deleted_at.is_(None),
                ExerciseSession.performed_exercise_id == exercise_id,
                WorkoutSession.status == "completed",
                WorkoutSession.local_date >= since,
            )
        )
    ).all()
    best: dict[date, float] = {}
    for row, day in rows:
        s = logged(row)
        if s.set_type not in pg.WORKING or s.status != "completed":
            continue
        est = pg.e1rm(s.load_kg, s.reps, s.rir, cfg)
        if est and est[1] == "high":
            best[day] = max(best.get(day, 0.0), est[0])
    return sorted(best.items())


async def volume(
    session: AsyncSession, user_id: UUID, since: date, cfg: ScienceDefaults
) -> dict[tuple[str, str], dict[date, float]]:
    """(muscle or kind, unit) -> week start -> amount. Hard sets credit secondary muscles 0.5."""
    rows = (
        await session.execute(
            select(SetLog, ExerciseSession.performed_exercise_id, WorkoutSession.local_date)
            .join(ExerciseSession, ExerciseSession.id == SetLog.exercise_session_id)
            .join(WorkoutSession, WorkoutSession.id == ExerciseSession.workout_session_id)
            .where(
                SetLog.user_id == user_id,
                SetLog.deleted_at.is_(None),
                WorkoutSession.status == "completed",
                WorkoutSession.local_date >= since,
            )
        )
    ).all()
    found = await exercise_repo.details(session, {e for _, e, _ in rows}, user_id)
    modality = {
        r.id: r.logging_modality
        for r in await exercise_repo.visible_rows(session, user_id, {e for _, e, _ in rows})
    }
    credit = cfg.training_number("secondary_set_credit")
    out: dict[tuple[str, str], dict[date, float]] = defaultdict(lambda: defaultdict(float))
    for row, exercise_id, day in rows:
        s, week = logged(row), week_start(day)
        if s.set_type not in pg.WORKING or s.status != "completed":
            continue
        kind = modality.get(exercise_id)
        if kind == "jump" and s.contacts:
            out[("lower_body_plyometrics", "contacts")][week] += s.contacts
        elif kind == "distance_time" and s.distance_m:
            out[("running", "metres")][week] += s.distance_m
        elif kind in ("load_reps", "bodyweight_reps", "assisted_reps") and pg.is_hard_set(s, cfg):
            for muscle, _, role in found[exercise_id].muscles if exercise_id in found else []:
                out[(muscle, "hard_sets")][week] += 1 if role == "primary" else credit
    return out


async def planned_per_week(session: AsyncSession, user_id: UUID) -> tuple[int, date | None] | None:
    """Training days a week in the active programme, and the date it was activated."""
    program = await session.scalar(
        select(TrainingProgram).where(
            TrainingProgram.user_id == user_id,
            TrainingProgram.status == "active",
            TrainingProgram.deleted_at.is_(None),
        )
    )
    if program is None:
        return None
    version = await session.scalar(
        select(ProgramVersion.id)
        .where(ProgramVersion.program_id == program.id)
        .order_by(ProgramVersion.version_number.desc())
        .limit(1)
    )
    count = await session.scalar(
        select(func.count())
        .select_from(ProgramDay)
        .join(ProgramWeek, ProgramWeek.id == ProgramDay.program_week_id)
        .where(
            ProgramWeek.program_version_id == version,
            ProgramWeek.week_number == 1,
            ProgramDay.intensity_tag.notin_(("rest", "play")),
        )
    )
    return (int(count), program.activated_on) if count else None


async def sessions_per_week(session: AsyncSession, user_id: UUID, since: date) -> dict[date, int]:
    counts: dict[date, int] = defaultdict(int)
    for w in await _completed_since(session, user_id, since):
        counts[week_start(w.local_date)] += 1
    return counts


# --- readiness -------------------------------------------------------------------------------


async def readiness_today(
    session: AsyncSession, user_id: UUID, day: date, cfg: ScienceDefaults
) -> str:
    row = await session.scalar(
        select(RecoveryLog).where(RecoveryLog.user_id == user_id, RecoveryLog.local_date == day)
    )
    return state_of(row, cfg)


def adjusted(prescription: dict[str, Any], state: str, cfg: ScienceDefaults) -> dict[str, Any]:
    """A prescription with poor-readiness changes applied (fewer sets, easier effort)."""
    if state != "poor":
        return prescription
    changed = pg.adjust(target(prescription), state, cfg)
    rir = changed.rir_target
    if rir is not None:
        rir = min(rir, 5)  # the Prescription schema's ceiling
    return prescription | {"sets": changed.sets, "rir_target": rir}


def check_day(day: date, today: date) -> None:
    if abs((day - today).days) > 1:
        raise ApiError(422, "invalid_date", "Readiness can only be logged for today.")
