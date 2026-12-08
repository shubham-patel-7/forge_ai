"""Builds the facts the insight rules read, from the existing services (build plan M8)."""

from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ProgressionHistory, RecoveryLog, WorkoutSession
from app.domain.insights import Facts
from app.domain.science_config import ScienceDefaults
from app.modules.nutrition import logs, targets
from app.modules.programs import service as programs
from app.modules.progression import service as progression
from app.modules.recovery.router import summary_for

MAX_LIFTS = 8  # the most-trained lifts in the window are enough to see a trend


async def facts(session: AsyncSession, user_id: UUID, cfg: ScienceDefaults, today: date) -> Facts:
    goal = await targets.current_goal(session, user_id)
    est = await targets.latest_estimate(session, user_id, cfg)  # the row keeps the reason code
    since = today - timedelta(days=int(cfg.coach_number("strength_window_days")))

    trained = (
        (
            await session.execute(
                select(ProgressionHistory.exercise_id)
                .where(
                    ProgressionHistory.user_id == user_id,
                    func.date(ProgressionHistory.created_at) >= since,
                )
                .group_by(ProgressionHistory.exercise_id)
                .order_by(func.count().desc())
                .limit(MAX_LIFTS)
            )
        )
        .scalars()
        .all()
    )
    names = {
        k: name for k, (_, name) in (await progression.lifts(session, user_id, trained)).items()
    }
    e1rm = {
        names[e]: await progression.strength_points(session, user_id, e, since, cfg)
        for e in trained
        if e in names
    }
    latest = await progression.latest(session, user_id, trained)
    plateaued = [
        names[e] for e, row in latest.items() if row.reason_code == "plateau" and e in names
    ]

    protein: list[tuple[float, float]] = []
    for back in range(1, 8):
        day = await logs.day(session, user_id, today - timedelta(days=back))
        if day.complete_logged_day and day.targets:
            protein.append((day.totals.protein_g, day.targets.protein_g))

    recent = (
        (
            await session.execute(
                select(RecoveryLog)
                .where(
                    RecoveryLog.user_id == user_id, RecoveryLog.local_date > today - timedelta(3)
                )
                .order_by(RecoveryLog.local_date)
            )
        )
        .scalars()
        .all()
    )
    by_day = {r.local_date: r for r in recent}
    readiness = [progression.state_of(by_day.get(today - timedelta(d)), cfg) for d in (2, 1, 0)]

    planned_day, *_ = await programs.today(session, user_id, cfg, today)
    week = await programs.week_intensities(session, user_id, today)
    monday = progression.week_start(today)
    planned = sum(1 for tag in (week or [])[: today.weekday()] if tag != "rest")
    done = await session.scalar(
        select(func.count()).where(
            WorkoutSession.user_id == user_id,
            WorkoutSession.status == "completed",
            WorkoutSession.local_date >= monday,
            WorkoutSession.local_date < today,
        )
    )
    recovery = await summary_for(session, user_id, cfg)
    return Facts(
        today=today,
        goal_type=goal.goal_type if goal else None,
        fast_loss=est is not None and "fast_loss" in est.data_quality.get("flags", []),
        e1rm=e1rm,
        protein_days=protein,
        maintenance_reason=est.insufficient_reason if est else "window_too_short",
        maintenance_proposed=est is not None and est.status == "proposed",
        readiness_recent=readiness,
        today_intensity=planned_day.intensity_tag if planned_day else None,
        planned_so_far=planned,
        done_so_far=done or 0,
        plateaued=plateaued,
        short_sleep=recovery.short_sleep_flag,
    )
