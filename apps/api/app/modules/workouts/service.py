"""Live workouts: start from a plan, apply the phone's queued operations, finish, history.

Operations are idempotent: each `client_op_id` is recorded once, so a repeat changes nothing
(rule 5). Sets are last-writer-wins on `client_updated_at` (ADR 0003). `done` is never stored.
"""

import base64
import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.ids import uuid7
from app.common.time import utcnow, zone
from app.db.models import (
    ClientOperation,
    Exercise,
    ProgramDay,
    ProgramDayExercise,
    ProgramVersion,
    ProgramWeek,
    TemplateSlot,
    TrainingProgram,
)
from app.db.models import ExerciseSession as ExerciseSessionRow
from app.db.models import SetLog as SetRow
from app.db.models import WorkoutSession as SessionRow
from app.deps import get_owned_or_404
from app.domain import progression as pg
from app.domain import workout as rules
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError, not_found
from app.modules.exercises import repo as exercise_repo
from app.modules.exercises import service as exercise_service
from app.modules.programs.schemas import Prescription
from app.modules.progression import service as progression
from app.modules.workouts import schemas as out
from app.sync import record_change

LIVE = ("active", "paused")
# A session nobody has touched for this long no longer blocks starting a new one.
STALE_AFTER = timedelta(hours=24)


# --- Reading ----------------------------------------------------------------------------


def _facts(row: SetRow, modality: str) -> rules.SetFacts:
    metrics = row.metrics or {}
    return rules.SetFacts(
        set_type=row.set_type,
        status=row.status,
        reps=row.reps,
        load_kg=float(row.load_kg) if row.load_kg is not None else None,
        duration_s=row.duration_s,
        distance_m=float(row.distance_m) if row.distance_m is not None else None,
        rir=float(row.rir) if row.rir is not None else None,
        metrics_modality=metrics.get("modality"),
        modality=modality,
    )


def _set_out(row: SetRow) -> out.SetLog:
    return out.SetLog(
        id=row.id,
        exercise_session_id=row.exercise_session_id,
        set_index=row.set_index,
        set_type=row.set_type,
        status=row.status,
        reps=row.reps,
        load_kg=float(row.load_kg) if row.load_kg is not None else None,
        duration_s=row.duration_s,
        distance_m=float(row.distance_m) if row.distance_m is not None else None,
        rir=float(row.rir) if row.rir is not None else None,
        rpe=float(row.rpe) if row.rpe is not None else None,
        metrics=row.metrics,
        pain_flag=row.pain_flag,
        notes=row.notes,
        client_updated_at=row.client_updated_at,
    )


async def _session_out(session: AsyncSession, user_id: UUID, row: SessionRow) -> out.WorkoutSession:
    exercises = list(
        (
            await session.execute(
                select(ExerciseSessionRow)
                .where(ExerciseSessionRow.workout_session_id == row.id)
                .order_by(ExerciseSessionRow.position)
            )
        ).scalars()
    )
    sets = list(
        (
            await session.execute(
                select(SetRow)
                .where(
                    SetRow.exercise_session_id.in_([e.id for e in exercises]),
                    SetRow.deleted_at.is_(None),
                )
                .order_by(SetRow.set_index)
            )
        ).scalars()
    )
    ids = {e.planned_exercise_id for e in exercises} | {e.performed_exercise_id for e in exercises}
    # Includes custom exercises since deleted: history must still name them.
    found = await session.execute(select(Exercise).where(Exercise.id.in_(ids))) if ids else None
    named = {
        s.id: s
        for s in await exercise_service.summaries(
            session, user_id, list(found.scalars()) if found else []
        )
    }
    tallies: list[rules.ExerciseTally] = []
    items: list[out.ExerciseSession] = []
    for e in exercises:
        mine = [s for s in sets if s.exercise_session_id == e.id]
        working = [s.status for s in mine if s.set_type in rules.WORKING_TYPES]
        tallies.append(
            rules.ExerciseTally(
                planned_sets=int(e.prescription_snapshot.get("sets", 0)),
                skipped=e.skipped,
                working_statuses=working,
            )
        )
        items.append(
            out.ExerciseSession(
                id=e.id,
                position=e.position,
                planned_exercise=named[e.planned_exercise_id],
                performed_exercise=named[e.performed_exercise_id],
                substitution_reason=e.substitution_reason,
                logging_modality=e.logging_modality,
                prescription_snapshot=Prescription.model_validate(e.prescription_snapshot),
                quality_over_fatigue=e.quality_over_fatigue,
                pain_flag=e.pain_flag or any(s.pain_flag for s in mine),
                skipped=e.skipped,
                done=rules.exercise_done(e.skipped, [s.status for s in mine]),
                sets=[_set_out(s) for s in mine],
            )
        )
    return out.WorkoutSession(
        id=row.id,
        status=row.status,
        program_day_id=row.program_day_id,
        program_version_id=row.program_version_id,
        intensity_tag=row.intensity_tag,
        local_date=row.local_date,
        timezone=row.timezone,
        started_at=row.started_at,
        completed_at=row.completed_at,
        active_duration_s=row.active_duration_s,
        progress_pct=rules.progress_pct(tallies),
        exercises=items,
    )


async def live_session(session: AsyncSession, user_id: UUID) -> SessionRow | None:
    return (
        await session.execute(
            select(SessionRow).where(SessionRow.user_id == user_id, SessionRow.status.in_(LIVE))
        )
    ).scalar_one_or_none()


async def active(session: AsyncSession, user_id: UUID) -> out.WorkoutSession | None:
    row = await live_session(session, user_id)
    return await _session_out(session, user_id, row) if row else None


async def get(session: AsyncSession, user_id: UUID, session_id: UUID) -> out.WorkoutSession:
    row = await get_owned_or_404(session, SessionRow, session_id, user_id)
    return await _session_out(session, user_id, row)


def _encode(row: SessionRow) -> str:
    raw = json.dumps([row.started_at.isoformat(), str(row.id)])
    return base64.urlsafe_b64encode(raw.encode()).decode()


async def history(
    session: AsyncSession, user_id: UUID, cursor: str | None, limit: int
) -> tuple[list[out.WorkoutSummary], str | None]:
    stmt = select(SessionRow).where(SessionRow.user_id == user_id)
    if cursor:
        try:
            started, ident = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            stmt = stmt.where(
                tuple_(SessionRow.started_at, SessionRow.id)
                < tuple_(datetime.fromisoformat(started), UUID(ident))
            )
        except (ValueError, TypeError):
            raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None
    rows = list(
        (
            await session.execute(
                stmt.order_by(SessionRow.started_at.desc(), SessionRow.id.desc()).limit(limit + 1)
            )
        ).scalars()
    )
    page = rows[:limit]
    # One query for every page of totals, through the view that leaves warm-ups out.
    totals = {
        r.workout_session_id: (r.n, r.volume)
        for r in await session.execute(
            text(
                """
                SELECT workout_session_id, count(*) AS n,
                       sum(load_kg * reps) FILTER (
                           WHERE logging_modality = 'load_reps'
                             AND load_kg IS NOT NULL AND reps IS NOT NULL) AS volume
                FROM working_set_logs WHERE workout_session_id = ANY(:ids)
                GROUP BY workout_session_id
                """
            ),
            {"ids": [r.id for r in page]},
        )
    }
    items = [
        out.WorkoutSummary(
            id=r.id,
            local_date=r.local_date,
            status=r.status,
            title=r.title,
            intensity_tag=r.intensity_tag,
            active_duration_s=r.active_duration_s,
            working_sets=totals.get(r.id, (0, None))[0],
            volume_kg=float(v) if (v := totals.get(r.id, (0, None))[1]) is not None else None,
        )
        for r in page
    ]
    return items, _encode(rows[limit - 1]) if len(rows) > limit else None


async def last_performance(
    session: AsyncSession, user_id: UUID, exercise_ids: Sequence[UUID]
) -> list[out.LastPerformance]:
    found: list[out.LastPerformance] = []
    for exercise_id in dict.fromkeys(exercise_ids):
        latest = (
            await session.execute(
                select(SessionRow, ExerciseSessionRow)
                .join(ExerciseSessionRow, ExerciseSessionRow.workout_session_id == SessionRow.id)
                .where(
                    SessionRow.user_id == user_id,
                    SessionRow.status == "completed",
                    ExerciseSessionRow.performed_exercise_id == exercise_id,
                    ExerciseSessionRow.skipped.is_(False),
                    ExerciseSessionRow.id.in_(
                        select(SetRow.exercise_session_id).where(
                            SetRow.status == "completed",
                            SetRow.set_type != "warmup",
                            SetRow.deleted_at.is_(None),
                        )
                    ),
                )
                .order_by(SessionRow.completed_at.desc())
                .limit(1)
            )
        ).first()
        if latest is None:
            continue
        workout_row, exercise_row = latest
        sets = (
            await session.execute(
                select(SetRow)
                .where(
                    SetRow.exercise_session_id == exercise_row.id,
                    SetRow.deleted_at.is_(None),
                    SetRow.status == "completed",
                    SetRow.set_type != "warmup",
                )
                .order_by(SetRow.set_index)
            )
        ).scalars()
        found.append(
            out.LastPerformance(
                exercise_id=exercise_id,
                local_date=workout_row.local_date,
                sets=[_set_out(s) for s in sets],
            )
        )
    return found


# --- Starting and finishing -------------------------------------------------------------


async def start(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, body: out.StartWorkoutRequest
) -> out.WorkoutSession:
    zone(body.timezone)
    if (existing := await session.get(SessionRow, body.id)) is not None:
        if existing.user_id != user_id:
            raise ApiError(409, "id_conflict", "That id is already in use.")
        return await _session_out(session, user_id, existing)  # a retried start

    live = await live_session(session, user_id)
    if live is not None and utcnow() - live.updated_at > STALE_AFTER:
        live.status = "abandoned"
        await session.flush()
        live = None
    if live is not None:
        raise ApiError(
            409,
            "session_in_progress",
            "A workout is already in progress.",
            (await _session_out(session, user_id, live)).model_dump(mode="json"),
        )

    title = intensity = None
    version_id: UUID | None = None
    snapshot: dict[str, Any] | None = None
    planned: list[tuple[TemplateSlot, ProgramDayExercise]] = []
    if body.program_day_id is not None:
        found = (
            await session.execute(
                select(ProgramDay, ProgramWeek, ProgramVersion)
                .join(ProgramWeek, ProgramWeek.id == ProgramDay.program_week_id)
                .join(ProgramVersion, ProgramVersion.id == ProgramWeek.program_version_id)
                .join(TrainingProgram, TrainingProgram.id == ProgramVersion.program_id)
                .where(
                    ProgramDay.id == body.program_day_id,
                    TrainingProgram.user_id == user_id,
                    TrainingProgram.deleted_at.is_(None),
                )
            )
        ).first()
        if found is None:
            not_found()
        day, week, version = found
        if day.intensity_tag == "rest":
            raise ApiError(422, "rest_day", "That is a rest day.")
        title, intensity, version_id = day.title, day.intensity_tag, version.id
        snapshot = {
            "version_number": version.version_number,
            "week_number": week.week_number,
            "phase_name": week.phase_name,
            "volume_multiplier": float(week.volume_multiplier),
            "is_planned_deload": week.is_planned_deload,
        }
        planned = [
            (s, c)
            for s, c in (
                await session.execute(
                    select(TemplateSlot, ProgramDayExercise)
                    .join(
                        ProgramDayExercise, ProgramDayExercise.template_slot_id == TemplateSlot.id
                    )
                    .where(TemplateSlot.program_day_id == day.id)
                    .order_by(TemplateSlot.position)
                )
            ).all()
        ]
    if len(body.exercise_session_ids) != len(planned):
        raise ApiError(
            422,
            "wrong_exercise_count",
            f"Expected {len(planned)} exercise ids, got {len(body.exercise_session_ids)}.",
        )

    row = SessionRow(
        id=body.id,
        user_id=user_id,
        program_day_id=body.program_day_id,
        program_version_id=version_id,
        title=title,
        status="active",
        intensity_tag=intensity,
        week_modifiers_snapshot=snapshot,
        local_date=body.local_date,
        timezone=body.timezone,
        started_at=body.started_at,
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:  # two devices started at once: the other one got there first
        await session.rollback()
        winner = await live_session(session, user_id)
        raise ApiError(
            409,
            "session_in_progress",
            "A workout is already in progress.",
            (await _session_out(session, user_id, winner)).model_dump(mode="json")
            if winner
            else None,
        ) from None

    heavy_floor = cfg.rail("min_rir_heavy_barbell_without_spotter")
    readiness = await progression.readiness_today(session, user_id, body.local_date, cfg)
    exercises = {
        e.id: e
        for e in (
            await session.execute(
                select(Exercise).where(Exercise.id.in_([c.exercise_id for _, c in planned]))
            )
        ).scalars()
    }
    for position, ((slot, chosen), new_id) in enumerate(
        zip(planned, body.exercise_session_ids, strict=True)
    ):
        exercise = exercises[chosen.exercise_id]
        session.add(
            ExerciseSessionRow(
                id=new_id,
                workout_session_id=row.id,
                user_id=user_id,
                planned_exercise_id=exercise.id,
                performed_exercise_id=exercise.id,
                template_slot_id=slot.id,
                position=position,
                logging_modality=exercise.logging_modality,
                prescription_snapshot=progression.adjusted(slot.prescription, readiness, cfg),
                quality_over_fatigue=slot.quality_over_fatigue,
                rir_floor=heavy_floor if exercise.heavy_barbell else 0,
            )
        )
    record_change(session, user_id, "workout_session", row.id, row.local_date)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise ApiError(409, "id_conflict", "An exercise id is already in use.") from None
    await session.commit()
    return await _session_out(session, user_id, row)


async def complete(
    session: AsyncSession,
    user_id: UUID,
    cfg: ScienceDefaults,
    session_id: UUID,
    body: out.CompleteWorkoutRequest,
) -> out.WorkoutSession:
    row = await get_owned_or_404(session, SessionRow, session_id, user_id)
    if row.status != "completed":  # finishing twice changes nothing
        row.status = "completed"
        row.completed_at = body.completed_at
        row.active_duration_s = max(row.active_duration_s, body.active_duration_s)
        row.notes = body.notes
        row.updated_at = utcnow()
        record_change(session, user_id, "workout_session", row.id, row.local_date)
        await session.flush()
        await progression.after_workout(session, user_id, row, cfg)
        await session.commit()
    return await _session_out(session, user_id, row)


# --- Applying the phone's queue ---------------------------------------------------------

Outcome = tuple[str, str | None]
APPLIED: Outcome = ("applied", None)
STALE: Outcome = ("stale_ignored", None)


def _rejected(reason: str) -> Outcome:
    return ("rejected", reason)


async def _own_exercise_session(
    session: AsyncSession, user_id: UUID, ident: UUID
) -> ExerciseSessionRow | None:
    # Someone else's id looks exactly like a missing one.
    return (
        await session.execute(
            select(ExerciseSessionRow).where(
                ExerciseSessionRow.id == ident, ExerciseSessionRow.user_id == user_id
            )
        )
    ).scalar_one_or_none()


async def _touch(session: AsyncSession, user_id: UUID, workout_id: UUID) -> None:
    await session.execute(
        update(SessionRow).where(SessionRow.id == workout_id).values(updated_at=utcnow())
    )
    record_change(session, user_id, "workout_session", workout_id)


def _set_values(op: out.UpsertSetOp) -> dict[str, Any]:
    s = op.set
    return {
        "set_index": s.set_index,
        "set_type": s.set_type,
        "status": s.status,
        "reps": s.reps,
        "load_kg": s.load_kg,
        "duration_s": s.duration_s,
        "distance_m": s.distance_m,
        "rir": s.rir,
        "rpe": s.rpe,
        "metrics": s.metrics.model_dump(mode="json", exclude_none=True) if s.metrics else None,
        "pain_flag": s.pain_flag,
        "notes": s.notes,
        "client_updated_at": op.client_updated_at,
        "server_received_at": utcnow(),
        "deleted_at": None,
    }


async def _upsert_set(session: AsyncSession, user_id: UUID, op: out.UpsertSetOp) -> Outcome:
    owner = await _own_exercise_session(session, user_id, op.set.exercise_session_id)
    if owner is None:
        return _rejected("Unknown exercise.")
    metrics = op.set.metrics
    problem = rules.validate_set(
        rules.SetFacts(
            set_type=op.set.set_type,
            status=op.set.status,
            reps=op.set.reps,
            load_kg=op.set.load_kg,
            duration_s=op.set.duration_s,
            distance_m=op.set.distance_m,
            rir=op.set.rir,
            metrics_modality=metrics.modality if metrics else None,
            metrics_time_s=getattr(metrics, "time_s", None),
        ),
        owner.logging_modality,
        quality=owner.quality_over_fatigue,
        rir_floor=float(owner.rir_floor),
    )
    if problem:
        return _rejected(problem)

    existing = await session.get(SetRow, op.set.id)
    if existing is not None and (
        existing.user_id != user_id or existing.exercise_session_id != owner.id
    ):
        return _rejected("Unknown set.")
    if existing is None:
        clash = await session.scalar(
            select(SetRow.id).where(
                SetRow.exercise_session_id == owner.id,
                SetRow.set_index == op.set.set_index,
                SetRow.deleted_at.is_(None),
            )
        )
        if clash is not None:
            return _rejected("That set position is already used.")
        session.add(
            SetRow(id=op.set.id, exercise_session_id=owner.id, user_id=user_id, **_set_values(op))
        )
    elif not rules.incoming_wins(op.client_updated_at, existing.client_updated_at):
        return STALE
    else:
        for key, value in _set_values(op).items():
            setattr(existing, key, value)
    await session.flush()
    await _touch(session, user_id, owner.workout_session_id)
    return APPLIED


async def _delete_set(session: AsyncSession, user_id: UUID, op: out.DeleteSetOp) -> Outcome:
    owner = await _own_exercise_session(session, user_id, op.exercise_session_id)
    if owner is None:
        return _rejected("Unknown exercise.")
    existing = await session.get(SetRow, op.set_id)
    if existing is not None and (
        existing.user_id != user_id or existing.exercise_session_id != owner.id
    ):
        return _rejected("Unknown set.")
    if existing is None:
        # The delete overtook its set: leave a tombstone so the older set cannot appear later.
        session.add(
            SetRow(
                id=op.set_id,
                exercise_session_id=owner.id,
                user_id=user_id,
                set_index=0,
                set_type="working",
                status="skipped",
                client_updated_at=op.client_updated_at,
                deleted_at=utcnow(),
            )
        )
    elif not rules.incoming_wins(op.client_updated_at, existing.client_updated_at):
        return STALE
    else:
        existing.deleted_at = utcnow()
        existing.client_updated_at = op.client_updated_at
        existing.server_received_at = utcnow()
    await session.flush()
    await _touch(session, user_id, owner.workout_session_id)
    return APPLIED


async def _swap(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, op: out.SwapExerciseOp
) -> Outcome:
    owner = await _own_exercise_session(session, user_id, op.exercise_session_id)
    if owner is None:
        return _rejected("Unknown exercise.")
    picked = await exercise_repo.visible_rows(session, user_id, [op.performed_exercise_id])
    if not picked:
        return _rejected("Unknown replacement exercise.")
    exercise = picked[0]
    owner.performed_exercise_id = exercise.id  # the planned one is never overwritten (rule 6)
    owner.substitution_reason = op.reason if exercise.id != owner.planned_exercise_id else None
    owner.logging_modality = exercise.logging_modality
    owner.rir_floor = (
        cfg.rail("min_rir_heavy_barbell_without_spotter") if exercise.heavy_barbell else 0
    )
    await _touch(session, user_id, owner.workout_session_id)
    return APPLIED


async def _add_exercise(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, op: out.AddExerciseOp
) -> Outcome:
    workout_row = await session.get(SessionRow, op.workout_session_id)
    if workout_row is None or workout_row.user_id != user_id:
        return _rejected("Unknown workout.")
    picked = await exercise_repo.visible_rows(session, user_id, [op.exercise_id])
    if not picked:
        return _rejected("Unknown exercise.")
    exercise = picked[0]
    if (existing := await session.get(ExerciseSessionRow, op.exercise_session_id)) is not None:
        same = existing.user_id == user_id and existing.workout_session_id == workout_row.id
        return (
            APPLIED
            if same and existing.planned_exercise_id == exercise.id
            else _rejected("Unknown exercise.")
        )
    count = await session.scalar(
        select(func.count())
        .select_from(ExerciseSessionRow)
        .where(ExerciseSessionRow.workout_session_id == workout_row.id)
    )
    position = max(0, min(op.position, count or 0))
    await session.execute(
        update(ExerciseSessionRow)
        .where(
            ExerciseSessionRow.workout_session_id == workout_row.id,
            ExerciseSessionRow.position >= position,
        )
        .values(position=ExerciseSessionRow.position + 1)
    )
    session.add(
        ExerciseSessionRow(
            id=op.exercise_session_id,
            workout_session_id=workout_row.id,
            user_id=user_id,
            planned_exercise_id=exercise.id,
            performed_exercise_id=exercise.id,
            position=position,
            logging_modality=exercise.logging_modality,
            prescription_snapshot={"rest_s": await _rest_for(session, user_id, exercise, cfg)},
            quality_over_fatigue=False,
            rir_floor=cfg.rail("min_rir_heavy_barbell_without_spotter")
            if exercise.heavy_barbell
            else 0,
        )
    )
    await session.flush()
    await _touch(session, user_id, workout_row.id)
    return APPLIED


async def _rest_for(
    session: AsyncSession, user_id: UUID, exercise: Exercise, cfg: ScienceDefaults
) -> int:
    patterns = (await exercise_repo.details(session, [exercise.id], user_id))[exercise.id].patterns
    pattern = patterns[0] if patterns else ""
    return pg.default_rest(pattern, heavy_barbell=exercise.heavy_barbell, cfg=cfg)


async def _reorder(session: AsyncSession, user_id: UUID, op: out.ReorderOp) -> Outcome:
    workout_row = await session.get(SessionRow, op.workout_session_id)
    if workout_row is None or workout_row.user_id != user_id:
        return _rejected("Unknown workout.")
    rows = {
        r.id: r
        for r in (
            await session.execute(
                select(ExerciseSessionRow).where(
                    ExerciseSessionRow.workout_session_id == workout_row.id
                )
            )
        ).scalars()
    }
    if set(op.exercise_session_ids) != set(rows) or len(op.exercise_session_ids) != len(rows):
        return _rejected("The order must list every exercise once.")
    for position, ident in enumerate(op.exercise_session_ids):
        rows[ident].position = position
    await session.flush()
    await _touch(session, user_id, workout_row.id)
    return APPLIED


async def _flag(session: AsyncSession, user_id: UUID, op: out.FlagExerciseOp) -> Outcome:
    owner = await _own_exercise_session(session, user_id, op.exercise_session_id)
    if owner is None:
        return _rejected("Unknown exercise.")
    if op.pain_flag is not None:
        owner.pain_flag = op.pain_flag
    if op.skipped is not None:
        owner.skipped = op.skipped
    await _touch(session, user_id, owner.workout_session_id)
    return APPLIED


async def _state(session: AsyncSession, user_id: UUID, op: out.SessionStateOp) -> Outcome:
    row = await session.get(SessionRow, op.workout_session_id)
    if row is None or row.user_id != user_id:
        return _rejected("Unknown workout.")
    if row.status not in LIVE:
        return STALE  # already finished or abandoned: the finish wins
    row.status = op.status
    row.active_duration_s = max(row.active_duration_s, op.active_duration_s)
    row.updated_at = utcnow()
    return APPLIED


async def apply_operations(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, ops: Sequence[out.SetOperation]
) -> out.SetOpsResponse:
    results: list[out.OpResult] = []
    for op in ops:
        savepoint = await session.begin_nested()
        claim = ClientOperation(
            id=uuid7(),
            user_id=user_id,
            client_op_id=op.client_op_id,
            op_type=op.op,
            result="applied",
        )
        session.add(claim)
        try:
            await session.flush()
        except IntegrityError:  # already seen: report the first outcome, change nothing
            await savepoint.rollback()
            first = await session.scalar(
                select(ClientOperation.result).where(
                    ClientOperation.user_id == user_id,
                    ClientOperation.client_op_id == op.client_op_id,
                )
            )
            results.append(
                out.OpResult(client_op_id=op.client_op_id, result="duplicate", reason=first)
            )
            continue
        match op:
            case out.UpsertSetOp():
                outcome = await _upsert_set(session, user_id, op)
            case out.DeleteSetOp():
                outcome = await _delete_set(session, user_id, op)
            case out.SwapExerciseOp():
                outcome = await _swap(session, user_id, cfg, op)
            case out.AddExerciseOp():
                outcome = await _add_exercise(session, user_id, cfg, op)
            case out.ReorderOp():
                outcome = await _reorder(session, user_id, op)
            case out.FlagExerciseOp():
                outcome = await _flag(session, user_id, op)
            case out.SessionStateOp():
                outcome = await _state(session, user_id, op)
        claim.result, claim.reason = outcome
        await session.flush()
        await savepoint.commit()
        results.append(
            out.OpResult(client_op_id=op.client_op_id, result=outcome[0], reason=outcome[1])
        )
    await session.commit()
    return out.SetOpsResponse(results=results, server_time=utcnow())
