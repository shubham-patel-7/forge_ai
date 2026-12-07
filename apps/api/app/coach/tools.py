"""The coach's tools (build plan §5.7). One registry, used by the rules coach and the LLM.

Read tools return deterministic data from the existing services. Proposal tools only add a
`pending_actions` row: nothing changes until the user confirms, and confirming runs the
owning service again so every rail is re-checked (ADR 0016).

The user is bound here, on the server. No tool takes a user id, so no tool can reach
another user's data, whatever the model asks for.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.time import utcnow
from app.config import get_settings
from app.db.models import PendingAction, PersonalRecord, UserProfile, WeightLog
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError
from app.modules.exercises.alternatives import alternatives
from app.modules.exercises.schemas import AlternativesRequest
from app.modules.nutrition import logs, targets
from app.modules.programs import service as programs
from app.modules.progression import service as progression
from app.modules.recovery.router import summary_for
from app.modules.workouts import service as workouts


@dataclass
class ToolContext:
    session: AsyncSession
    user_id: UUID
    cfg: ScienceDefaults
    today: date
    proposals: list[PendingAction] = field(default_factory=list)


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoParams(Params):
    pass


class ExerciseParams(Params):
    exercise_id: UUID


class AlternativesParams(Params):
    exercise_id: UUID
    unavailable_equipment: list[str] = Field(default=[], max_length=10)


class NutritionParams(Params):
    days: int = Field(default=7, ge=1, le=28)


class CalorieProposal(Params):
    goal_type: Literal["fat_loss", "maintenance", "muscle_gain"]
    rate_pct_per_week: float | None = Field(default=None, ge=0, le=2)
    surplus_pct: float | None = Field(default=None, ge=0, le=50)
    reason: str = Field(max_length=300)


class SwapProposal(Params):
    exercise_session_id: UUID
    performed_exercise_id: UUID
    reason: str = Field(max_length=300)


Runner = Callable[[ToolContext, Any], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    params: type[Params]
    run: Runner
    proposes: bool = False

    def schema(self) -> dict[str, Any]:
        """Strict JSON schema: every property listed as required, no extra properties."""
        raw = self.params.model_json_schema()
        props = raw.get("properties", {})
        for p in props.values():
            p.pop("default", None)
            p.pop("title", None)
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": props,
                "required": list(props),
                "additionalProperties": False,
            },
            "strict": True,
        }


def _num(v: Any, places: int = 1) -> float | None:
    return round(float(v), places) if v is not None else None


async def get_profile(tc: ToolContext, _: NoParams) -> dict[str, Any]:
    row = await tc.session.scalar(select(UserProfile).where(UserProfile.user_id == tc.user_id))
    goal = await targets.current_goal(tc.session, tc.user_id)
    return {
        "experience_level": row.experience_level if row else None,
        "primary_goal": row.primary_goal if row else None,
        "training_days_per_week": row.training_days_per_week if row else None,
        "diet_type": row.diet_type if row else None,
        "nutrition_goal": (
            {
                "goal_type": goal.goal_type,
                "calories_kcal": _num(goal.targets.calories_kcal, 0),
                "protein_g": _num(goal.targets.protein_g, 0),
                "rate_pct_per_week": _num(goal.effective_rate_pct_per_week, 2),
            }
            if goal
            else None
        ),
    }


async def get_today_workout(tc: ToolContext, _: NoParams) -> dict[str, Any]:
    day, week, phase, flags, kind = await programs.today(tc.session, tc.user_id, tc.cfg, tc.today)
    live = await workouts.active(tc.session, tc.user_id)
    return {
        "date": tc.today.isoformat(),
        "kind": kind,
        "title": day.title if day else None,
        "intensity": day.intensity_tag if day else None,
        "week_number": week,
        "phase": phase,
        "notes": flags,
        "exercises": [
            {
                "exercise_id": str(s.resolved_exercise.id),
                "name": s.resolved_exercise.name,
                **s.prescription.model_dump(exclude_none=True, exclude={"notes", "rest_s"}),
            }
            for s in (day.slots if day else [])
            if s.resolved_exercise
        ],
        "live_session": (
            {
                "workout_session_id": str(live.id),
                "exercises": [
                    {
                        "exercise_session_id": str(e.id),
                        "exercise_id": str(e.performed_exercise.id),
                        "name": e.performed_exercise.name,
                        "done": e.done,
                    }
                    for e in live.exercises
                ],
            }
            if live
            else None
        ),
    }


async def get_exercise_history(tc: ToolContext, p: ExerciseParams) -> dict[str, Any]:
    exercise = await progression.visible_exercise_or_404(tc.session, tc.user_id, p.exercise_id)
    since = tc.today - timedelta(weeks=12)
    points = await progression.strength_points(tc.session, tc.user_id, p.exercise_id, since, tc.cfg)
    last = await workouts.last_performance(tc.session, tc.user_id, [p.exercise_id])
    return {
        "exercise_id": str(exercise.id),
        "name": exercise.name,
        "e1rm_kg_by_day": [{"date": d.isoformat(), "e1rm_kg": _num(v)} for d, v in points],
        "last_performance": last[0].model_dump(mode="json") if last else None,
    }


async def get_progression_recommendation(tc: ToolContext, p: ExerciseParams) -> dict[str, Any]:
    exercise = await progression.visible_exercise_or_404(tc.session, tc.user_id, p.exercise_id)
    found = await progression.latest(tc.session, tc.user_id, [p.exercise_id])
    row = found.get(p.exercise_id)
    if row is None:
        return {"exercise_id": str(exercise.id), "name": exercise.name, "action": "none_yet"}
    return {
        "exercise_id": str(exercise.id),
        "name": exercise.name,
        "action": row.action,
        "new_load_kg": _num(row.new_load_kg),
        "new_reps": row.new_reps,
        "new_sets": row.new_sets,
        "reason_code": row.reason_code,
        "reason": progression.explain(row),
        "confidence": row.confidence,
    }


async def get_maintenance_estimate(tc: ToolContext, _: NoParams) -> dict[str, Any]:
    m = await targets.latest_maintenance(tc.session, tc.user_id, tc.cfg)

    def kcal(v: Any) -> float | None:
        return _num(v.value, 0) if v else None

    weights = (
        (
            await tc.session.execute(
                select(WeightLog)
                .where(
                    WeightLog.user_id == tc.user_id,
                    WeightLog.local_date >= tc.today - timedelta(28),
                )
                .order_by(WeightLog.local_date)
            )
        )
        .scalars()
        .all()
    )
    trend = [w for w in weights if w.trend_weight_kg is not None]
    return {
        "estimate_id": str(m.id) if m.id else None,
        "status": m.status,
        "insufficient_reason": m.insufficient_reason,
        "observed_tdee_kcal": kcal(m.observed_tdee_kcal),
        "formula_tdee_kcal": kcal(m.formula_tdee_kcal),
        "blended_tdee_kcal": kcal(m.blended_tdee_kcal),
        "current_maintenance_kcal": _num(m.base_maintenance_kcal, 0),
        "proposed_change_pct": _num(m.proposed_change_pct),
        "proposed_calories_kcal": _num(m.proposed_calories_kcal, 0),
        "flags": m.flags,
        "trend_weight_kg": {
            "first": _num(trend[0].trend_weight_kg) if trend else None,
            "first_date": trend[0].local_date.isoformat() if trend else None,
            "latest": _num(trend[-1].trend_weight_kg) if trend else None,
            "latest_date": trend[-1].local_date.isoformat() if trend else None,
            "weigh_ins_28d": len(weights),
        },
    }


async def get_nutrition_summary(tc: ToolContext, p: NutritionParams) -> dict[str, Any]:
    start = tc.today - timedelta(days=p.days)
    week = await logs.summary(tc.session, tc.user_id, start, tc.today - timedelta(days=1))
    today = await logs.day(tc.session, tc.user_id, tc.today)
    t, eaten = today.targets, today.totals

    def left(name: str) -> float | None:
        return _num(getattr(t, name) - getattr(eaten, name), 0) if t else None

    return {
        "today": {
            "date": tc.today.isoformat(),
            "eaten": {k: _num(v, 0) for k, v in eaten.model_dump().items() if v is not None},
            "targets": (
                {k: _num(v, 0) for k, v in t.model_dump().items() if v is not None} if t else None
            ),
            "left": {n: left(n) for n in ("calories_kcal", "protein_g", "fat_g", "carbs_g")},
        },
        "last_days": {
            "days": p.days,
            "average_intake": (
                {
                    k: _num(v, 0)
                    for k, v in week.average_intake.model_dump().items()
                    if v is not None
                }
                if week.average_intake
                else None
            ),
            "complete_days": week.complete_days,
            "logged_days": week.logged_days,
            "adherence_pct": _num(week.adherence_pct),
        },
    }


async def get_alternatives(tc: ToolContext, p: AlternativesParams) -> dict[str, Any]:
    live = await workouts.active(tc.session, tc.user_id)
    found = await alternatives(
        tc.session,
        tc.user_id,
        AlternativesRequest(
            exercise_id=p.exercise_id,
            workout_session_id=live.id if live else None,
            unavailable_equipment=p.unavailable_equipment,
        ),
    )
    return {
        "status": found.status,
        "alternatives": [
            {
                "exercise_id": str(a.exercise.id),
                "name": a.exercise.name,
                "fidelity": a.fidelity,
                "explanation": a.explanation,
            }
            for a in found.alternatives
        ],
    }


async def get_recovery_summary(tc: ToolContext, _: NoParams) -> dict[str, Any]:
    return (await summary_for(tc.session, tc.user_id, tc.cfg)).model_dump(mode="json")


async def get_personal_records(tc: ToolContext, _: NoParams) -> dict[str, Any]:
    rows = (
        (
            await tc.session.execute(
                select(PersonalRecord)
                .where(PersonalRecord.user_id == tc.user_id, PersonalRecord.record_type == "e1rm")
                .order_by(PersonalRecord.achieved_on.desc(), PersonalRecord.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    best: dict[UUID, PersonalRecord] = {}
    for r in rows:  # each record beat the last, so the newest is the best
        best.setdefault(r.exercise_id, r)
    names = await progression.lifts(tc.session, tc.user_id, best)
    return {
        "estimated_1rm_records": [
            {
                "name": names[e][1] if e in names else "",
                "e1rm_kg": _num(r.value),
                "achieved_on": r.achieved_on.isoformat(),
            }
            for e, r in list(best.items())[:10]
        ]
    }


async def get_weekly_volume(tc: ToolContext, _: NoParams) -> dict[str, Any]:
    monday = progression.week_start(tc.today)
    found = await progression.volume(tc.session, tc.user_id, monday, tc.cfg)
    return {
        "week_start": monday.isoformat(),
        "hard_sets_by_muscle": {
            muscle: _num(sum(weeks.values()))
            for (muscle, unit), weeks in sorted(found.items())
            if unit == "hard_sets"
        },
        "max_auto_suggested_sets": _num(tc.cfg.rail("max_weekly_hard_sets_per_muscle"), 0),
    }


def _expires() -> datetime:
    return utcnow() + timedelta(hours=get_settings().coach_action_ttl_h)


async def propose(
    tc: ToolContext, action_type: str, summary: str, payload: dict[str, Any]
) -> PendingAction:
    """A pending action, reused when the same proposal is already waiting."""
    same = (
        await tc.session.execute(
            select(PendingAction).where(
                PendingAction.user_id == tc.user_id,
                PendingAction.action_type == action_type,
                PendingAction.status == "pending",
                PendingAction.expires_at > utcnow(),
            )
        )
    ).scalars()
    row = next((r for r in same if r.payload == payload), None)
    if row is None:
        row = PendingAction(
            user_id=tc.user_id,
            action_type=action_type,
            summary=summary,
            payload=payload,
            expires_at=_expires(),
        )
        tc.session.add(row)
        await tc.session.flush()
    tc.proposals.append(row)
    return row


async def propose_calorie_target(tc: ToolContext, p: CalorieProposal) -> dict[str, Any]:
    goal: dict[str, Any] = {"goal_type": p.goal_type}
    if p.goal_type == "fat_loss" and p.rate_pct_per_week is not None:
        goal |= {"deficit_input_kind": "rate_pct", "deficit_input_value": p.rate_pct_per_week}
    if p.goal_type == "muscle_gain" and p.surplus_pct is not None:
        goal["surplus_pct"] = p.surplus_pct
    words = {"fat_loss": "fat loss", "maintenance": "maintenance", "muscle_gain": "muscle gain"}
    detail = (
        f" at {p.rate_pct_per_week}% of body weight a week" if "deficit_input_value" in goal else ""
    )
    row = await propose(
        tc, "calorie_target", f"Set a {words[p.goal_type]} goal{detail}. {p.reason}", goal
    )
    return {"proposed_action_id": str(row.id), "status": "waiting_for_user_confirmation"}


async def propose_exercise_swap(tc: ToolContext, p: SwapProposal) -> dict[str, Any]:
    live = await workouts.active(tc.session, tc.user_id)
    slot = (
        next((e for e in live.exercises if e.id == p.exercise_session_id), None) if live else None
    )
    if slot is None:
        raise ApiError(404, "not_found", "That exercise is not in your live workout.")
    picked = await progression.visible_exercise_or_404(
        tc.session, tc.user_id, p.performed_exercise_id
    )
    row = await propose(
        tc,
        "exercise_swap",
        f"Swap {slot.performed_exercise.name} for {picked.name} today. {p.reason}",
        p.model_dump(mode="json"),
    )
    return {"proposed_action_id": str(row.id), "status": "waiting_for_user_confirmation"}


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in (
        Tool("get_profile", "The user's training profile and current nutrition goal.",
             NoParams, get_profile),
        Tool("get_today_workout", "Today's planned session and any live workout, with "
             "exercise ids.", NoParams, get_today_workout),
        Tool("get_exercise_history", "Estimated 1RM by day (12 weeks) and the last "
             "performance of one exercise.", ExerciseParams, get_exercise_history),
        Tool("get_progression_recommendation", "The engine's next-session recommendation "
             "for one exercise, with its reason.", ExerciseParams, get_progression_recommendation),
        Tool("get_maintenance_estimate", "Maintenance calories from the user's own logs, "
             "the formula estimate, any proposed change and the weight trend.",
             NoParams, get_maintenance_estimate),
        Tool("get_nutrition_summary", "Today's intake, targets and what is left, plus the "
             "average of the last days.", NutritionParams, get_nutrition_summary),
        Tool("get_alternatives", "Ranked alternatives for an exercise with the user's "
             "equipment and limitations.", AlternativesParams, get_alternatives),
        Tool("get_recovery_summary", "Today's readiness and recent sleep.",
             NoParams, get_recovery_summary),
        Tool("get_personal_records", "The best estimated 1RM per lift.",
             NoParams, get_personal_records),
        Tool("get_weekly_volume", "Hard sets per muscle so far this week.",
             NoParams, get_weekly_volume),
        Tool("propose_calorie_target", "Propose a new nutrition goal. The user must confirm; "
             "safety rails are applied when they do.", CalorieProposal, propose_calorie_target,
             proposes=True),
        Tool("propose_exercise_swap", "Propose swapping an exercise in the live workout. The "
             "user must confirm.", SwapProposal, propose_exercise_swap, proposes=True),
    )
}  # fmt: skip


async def call(tc: ToolContext, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Run one tool. Arguments are validated; unknown fields and tools are refused."""
    tool = TOOLS.get(name)
    if tool is None:
        raise ApiError(422, "unknown_tool", f"There is no tool called {name}.")
    return await tool.run(tc, tool.params.model_validate(args))
