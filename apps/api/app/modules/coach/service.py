"""Coach use cases behind the HTTP routes (ADR 0016): chat, insights, proposals."""

import base64
import binascii
import re
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.coach import chat, guard, rules_chat, tools
from app.coach.context import facts
from app.coach.llm import LLMError
from app.coach.tools import ToolContext
from app.common.time import utcnow
from app.config import Settings
from app.db.models import (
    CoachConversation,
    CoachMessage,
    PendingAction,
    RecommendationAuditLog,
)
from app.domain import insights
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError, not_found
from app.modules.equipment.service import user_today
from app.modules.foods import service as foods
from app.modules.nutrition import schemas as ns
from app.modules.nutrition import targets
from app.modules.workouts import schemas as ws
from app.modules.workouts import service as workouts

HISTORY_MESSAGES = 10
SCOPES: dict[str, set[str]] = {
    "nutrition": {"fast_loss", "fast_loss_and_strength_drop", "protein_low",
                  "maintenance_needs_data", "maintenance_proposal"},
    "workout": {"poor_readiness_heavy_day", "plateau", "missed_sessions", "short_sleep"},
    "progress": {"fast_loss", "fast_loss_and_strength_drop", "plateau", "maintenance_proposal"},
}  # fmt: skip


def _audit(
    session: AsyncSession,
    user_id: UUID,
    kind: str,
    version: str,
    inputs: dict[str, Any],
    output: dict[str, Any],
    validator: dict[str, Any] | None = None,
) -> None:
    session.add(
        RecommendationAuditLog(
            user_id=user_id,
            kind=kind,
            model_or_engine_version=version,
            inputs_ref=inputs,
            output=output,
            validator_result=validator,
        )
    )


async def _context(session: AsyncSession, user_id: UUID, cfg: ScienceDefaults) -> ToolContext:
    return ToolContext(session, user_id, cfg, await user_today(session, user_id))


async def _conversation(
    session: AsyncSession, user_id: UUID, conversation_id: UUID
) -> CoachConversation:
    row = await session.get(CoachConversation, conversation_id)
    if row is None or row.user_id != user_id:
        not_found()
    return row


async def send(
    session: AsyncSession,
    user_id: UUID,
    conversation_id: UUID | None,
    message: str,
    cfg: ScienceDefaults,
    settings: Settings,
) -> tuple[CoachConversation, CoachMessage, list[PendingAction]]:
    if conversation_id:
        convo = await _conversation(session, user_id, conversation_id)
    else:
        convo = CoachConversation(user_id=user_id, title=message.strip()[:60])
        session.add(convo)
        await session.flush()
    earlier = (
        (
            await session.execute(
                select(CoachMessage)
                .where(CoachMessage.conversation_id == convo.id)
                .order_by(CoachMessage.created_at.desc())
                .limit(HISTORY_MESSAGES)
            )
        )
        .scalars()
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in reversed(earlier)]
    session.add(CoachMessage(user_id=user_id, conversation_id=convo.id, role="user",
                             content=message))  # fmt: skip
    tc = await _context(session, user_id, cfg)
    result = await chat.turn(tc, settings, message, history)
    reply = CoachMessage(
        user_id=user_id,
        conversation_id=convo.id,
        role="assistant",
        content=result.text,
        cards=result.cards,
        mode=result.mode,
        model=result.model,
        input_tokens=sum(result.tokens[0::2]) if result.model else None,
        output_tokens=result.tokens[1] if result.model else None,
        cost_usd=result.cost,
    )
    session.add(reply)
    await session.flush()
    for action in tc.proposals:
        action.coach_message_id = reply.id
    convo.updated_at = utcnow()
    _audit(
        session, user_id, result.audit_kind, result.version,
        {"message": chat.digest(message), "history": len(history)},
        {"reply": chat.digest(result.text), "mode": result.mode,
         "proposals": [str(a.id) for a in tc.proposals]} | result.detail,
        {"unsupported_numbers": result.detail.get("unsupported_numbers", [])}
        if result.audit_kind == "validator_fallback" else None,
    )  # fmt: skip
    await session.commit()
    return convo, reply, list(tc.proposals)


async def _insights(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults
) -> list[tuple[insights.Insight, PendingAction | None]]:
    tc = await _context(session, user_id, cfg)
    found = insights.evaluate(await facts(session, user_id, cfg, tc.today), cfg)
    out: list[tuple[insights.Insight, PendingAction | None]] = []
    for item in found:
        action = None
        if item.proposes == "slower_loss":
            rate = cfg.nut("fat_loss_rate_default_pct")
            await tools.call(tc, "propose_calorie_target", {
                "goal_type": "fat_loss", "rate_pct_per_week": rate, "surplus_pct": None,
                "reason": item.title + ".",
            })  # fmt: skip
            action = tc.proposals[-1]
        elif item.proposes == "maintenance_adjust":
            m = await targets.latest_maintenance(session, user_id, cfg)
            if m.id and m.status == "proposed":
                action = await tools.propose(
                    tc, "maintenance_adjust",
                    f"Update your daily target to {m.proposed_calories_kcal:.0f} kcal "
                    "from your own logs.",
                    {"estimate_id": str(m.id)},
                )  # fmt: skip
        out.append((item, action))
    return out


async def recommendations(
    session: AsyncSession, user_id: UUID, cfg: ScienceDefaults
) -> tuple[list[tuple[insights.Insight, PendingAction | None]], list[insights.Insight]]:
    """The insights, then today's plan items (session, food left, habits)."""
    found = await _insights(session, user_id, cfg)
    tc = await _context(session, user_id, cfg)
    w = await tools.call(tc, "get_today_workout", {})
    n = (await tools.call(tc, "get_nutrition_summary", {"days": 7}))["today"]
    today: list[insights.Insight] = []
    if w["kind"] == "training" and w["title"]:
        names = ", ".join(e["name"] for e in w["exercises"][:4])
        today.append(insights.Insight("today_session", "info", f"Today: {w['title']}",
                                      f"{w['intensity'].capitalize()} day. {names}."))  # fmt: skip
    elif w["kind"] in ("rest", "play"):
        today.append(insights.Insight("today_session", "info", "Today: rest day",
                                      "Recovery is part of the plan. A walk is fine."))  # fmt: skip
    if n["targets"]:
        left = n["left"]
        today.append(insights.Insight(
            "today_food", "info", "Food today",
            f"{left['calories_kcal']:.0f} kcal and {left['protein_g']:.0f} g protein left.",
        ))  # fmt: skip
    for h in await targets.habits(session, user_id, cfg=cfg):
        unit = "steps" if h.habit == "steps" else "hours of sleep"
        today.append(insights.Insight(
            f"today_{h.habit}", "info", "Steps" if h.habit == "steps" else "Sleep",
            f"Target {h.target_min:.0f}-{h.target_max:.0f} {unit}; on target "
            f"{h.days_on_target_7d} of the last 7 days.",
        ))  # fmt: skip
    for _, action in found:
        if action is not None:
            _audit(session, user_id, "proposal", insights.ENGINE_VERSION,
                   {"source": "insights"}, {"action_id": str(action.id),
                                            "action_type": action.action_type})  # fmt: skip
    await session.commit()
    return found, today


async def analyze(
    session: AsyncSession, user_id: UUID, scope: str, cfg: ScienceDefaults
) -> list[tuple[insights.Insight, PendingAction | None]]:
    found = await _insights(session, user_id, cfg)
    await session.commit()
    wanted = SCOPES.get(scope)
    return [(i, a) for i, a in found if wanted is None or i.reason_code in wanted]


async def list_conversations(
    session: AsyncSession, user_id: UUID, before: tuple[Any, UUID] | None, limit: int
) -> list[CoachConversation]:
    stmt = select(CoachConversation).where(CoachConversation.user_id == user_id)
    if before:
        at, ident = before
        stmt = stmt.where(
            (CoachConversation.updated_at < at)
            | ((CoachConversation.updated_at == at) & (CoachConversation.id < ident))
        )
    order = (CoachConversation.updated_at.desc(), CoachConversation.id.desc())
    return list((await session.execute(stmt.order_by(*order).limit(limit + 1))).scalars())


async def conversation_detail(
    session: AsyncSession, user_id: UUID, conversation_id: UUID
) -> tuple[CoachConversation, list[CoachMessage], dict[UUID, list[PendingAction]]]:
    convo = await _conversation(session, user_id, conversation_id)
    messages = list(
        (
            await session.execute(
                select(CoachMessage)
                .where(CoachMessage.conversation_id == convo.id)
                .order_by(CoachMessage.created_at, CoachMessage.id)
            )
        ).scalars()
    )
    actions = (
        await session.execute(
            select(PendingAction).where(
                PendingAction.coach_message_id.in_([m.id for m in messages])
            )
        )
    ).scalars()
    by_message: dict[UUID, list[PendingAction]] = {}
    for a in actions:
        if a.coach_message_id:
            by_message.setdefault(a.coach_message_id, []).append(a)
    return convo, messages, by_message


async def delete_conversation(session: AsyncSession, user_id: UUID, conversation_id: UUID) -> None:
    convo = await _conversation(session, user_id, conversation_id)
    await session.execute(delete(CoachConversation).where(CoachConversation.id == convo.id))
    await session.commit()


async def _expire(session: AsyncSession, user_id: UUID) -> None:
    await session.execute(
        update(PendingAction)
        .where(
            PendingAction.user_id == user_id,
            PendingAction.status == "pending",
            PendingAction.expires_at <= utcnow(),
        )
        .values(status="expired")
    )


async def list_actions(session: AsyncSession, user_id: UUID) -> list[PendingAction]:
    await _expire(session, user_id)
    await session.commit()
    return list(
        (
            await session.execute(
                select(PendingAction)
                .where(PendingAction.user_id == user_id, PendingAction.status == "pending")
                .order_by(PendingAction.created_at.desc())
            )
        ).scalars()
    )


async def _owned_action(session: AsyncSession, user_id: UUID, action_id: UUID) -> PendingAction:
    await _expire(session, user_id)
    row = (
        await session.execute(
            select(PendingAction)
            .where(PendingAction.id == action_id, PendingAction.user_id == user_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        not_found()
    if row.status != "pending":
        raise ApiError(409, f"action_{row.status}", f"This proposal is already {row.status}.")
    return row


async def _apply(
    session: AsyncSession, user_id: UUID, row: PendingAction, today: date, cfg: ScienceDefaults
) -> dict[str, Any]:
    """Run the owning service, so its rails decide, exactly as if the user did it by hand."""
    p = row.payload
    if row.action_type == "calorie_target":
        goal = await targets.set_goal(
            session, user_id, ns.GoalRequest.model_validate(p | {"starts_on": today}), cfg
        )
        return {
            "goal_id": str(goal.id),
            "calories_kcal": goal.targets.calories_kcal,
            "clamped_by_rail": goal.clamped_by_rail,
            "rail_notices": [n.model_dump(mode="json") for n in goal.rail_notices],
        }
    if row.action_type == "maintenance_adjust":
        m = await targets.decide(session, user_id, UUID(p["estimate_id"]), "approve", cfg)
        return {"status": m.status, "calories_kcal": m.proposed_calories_kcal}
    if row.action_type == "exercise_swap":
        op = ws.SwapExerciseOp(
            op="swap_exercise",
            client_op_id=row.id,  # confirming twice is harmless
            client_updated_at=utcnow(),
            exercise_session_id=UUID(p["exercise_session_id"]),
            performed_exercise_id=UUID(p["performed_exercise_id"]),
            reason=p["reason"],
        )
        done = (await workouts.apply_operations(session, user_id, cfg, [op])).results[0]
        if done.result != "applied":
            raise ApiError(409, "swap_rejected", done.reason or "The swap could not be applied.")
        return {"result": done.result}
    raise ApiError(422, "unknown_action", "This proposal type can't be applied.")


async def decide(
    session: AsyncSession, user_id: UUID, action_id: UUID, confirm: bool, cfg: ScienceDefaults
) -> PendingAction:
    row = await _owned_action(session, user_id, action_id)
    if confirm:
        today = await user_today(session, user_id)
        try:
            row.result = await _apply(session, user_id, row, today, cfg)
            row.status = "confirmed"
        except ApiError as err:  # a rail or stale data said no: nothing was changed
            await session.rollback()
            row = await _owned_action(session, user_id, action_id)
            row.status, row.result = "failed", {"code": err.code, "message": err.message}
    else:
        row.status = "declined"
    row.decided_at = utcnow()
    _audit(session, user_id, "confirm" if confirm else "decline", "coach-actions-1",
           {"action_id": str(row.id), "action_type": row.action_type},
           {"status": row.status, "code": (row.result or {}).get("code")})  # fmt: skip
    await session.commit()
    await session.refresh(row)
    return row


def status(settings: Settings) -> tuple[bool, list[str]]:
    return guard.configured(settings), list(rules_chat.SUGGESTIONS)


_LINE = re.compile(r"^\s*(.+?)\s*\|\s*(\d{1,4})\s*$")
MAX_PHOTO_BYTES = 5 * 1024 * 1024


async def food_photo(
    session: AsyncSession, user_id: UUID, image_b64: str, media_type: str, settings: Settings
) -> list[tuple[str, int, list[Any]]]:
    """Foods the model sees in a photo, each matched to food search. Logs nothing, keeps
    nothing: the user picks and logs foods through the normal food log."""
    if reason := await guard.blocked(session, user_id, settings):
        raise ApiError(503, "coach_ai_unavailable", "Photo suggestions need the AI coach.",
                       {"reason": reason})  # fmt: skip
    try:
        raw = base64.b64decode(image_b64, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(422, "invalid_image", "The image is not valid base64.") from None
    if len(raw) > MAX_PHOTO_BYTES:
        raise ApiError(413, "image_too_large", "Use a photo under 5 MB.")
    client = chat.make_client(settings)
    try:
        resp = await client.describe_food_photo(image_b64, media_type)
    except LLMError:
        guard.BREAKER.failed()
        raise ApiError(503, "coach_ai_unavailable", "Photo suggestions are unavailable.") from None
    guard.BREAKER.succeeded()
    tokens = (resp.input_tokens, resp.output_tokens, resp.cache_read_tokens,
              resp.cache_write_tokens)  # fmt: skip
    out: list[tuple[str, int, list[Any]]] = []
    for line in resp.text.splitlines()[:10]:
        if m := _LINE.match(line):
            name, grams = m.group(1)[:80], int(m.group(2))
            found, _ = await foods.search(session, user_id, name, None, None, None, 3)
            out.append((name, grams, found))
    # Kept as a conversation so the cost counts against the caps and the user can see it.
    convo = CoachConversation(user_id=user_id, title="Food photo")
    session.add(convo)
    await session.flush()
    listed = "; ".join(f"{n}, about {g} g (estimated)" for n, g, _ in out) or "No foods found."
    session.add(CoachMessage(user_id=user_id, conversation_id=convo.id, role="assistant",
                             content=f"Foods in your photo: {listed}", mode="llm",
                             model=client.model,
                             cost_usd=guard.cost_usd(settings, tokens)))  # fmt: skip
    _audit(session, user_id, "chat", "food-photo-1", {"image": chat.digest(image_b64)},
           {"foods": len(out)})  # fmt: skip
    await session.commit()
    return out
