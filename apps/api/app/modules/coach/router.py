"""HTTP surface of the coach (build plan M8, ADR 0016).

The rules coach answers from the user's own data with plain code and costs nothing. The AI
coach (Claude) answers only when it is switched on, has a key and a spending cap, and the
user has given `ai_coach` consent; otherwise the rules coach answers. Nothing else in the
app depends on the coach: with `coach_enabled` off every route here returns 503 and the
tracker, calculators and food logger work as before (rule 2).
"""

import base64
import json
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import Field

from app.common.schemas import ApiModel, Cursor, Limit, Page
from app.config import get_settings
from app.db.models import CoachMessage as MessageRow
from app.db.models import PendingAction as ActionRow
from app.deps import CurrentUser, SessionDep, SettingsDep, current_user
from app.domain import insights as ins
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError, ErrorResponse
from app.modules.coach import service
from app.modules.foods.schemas import FoodSummary
from app.ratelimit import get_rate_limiter
from app.science import get_science_defaults


def coach_on() -> None:
    if not get_settings().coach_enabled:
        raise ApiError(503, "coach_off", "The coach is switched off.")


COACH_OFF: dict[int | str, dict[str, Any]] = {
    503: {"model": ErrorResponse, "description": "Coach switched off, or the AI is unavailable"}
}
router = APIRouter(
    prefix="/coach",
    tags=["coach"],
    dependencies=[Depends(current_user), Depends(coach_on)],
    responses=COACH_OFF,
)
ScienceDep = Annotated[ScienceDefaults, Depends(get_science_defaults)]

ActionType = Literal["calorie_target", "exercise_swap", "maintenance_adjust"]


class PendingAction(ApiModel):
    id: UUID
    action_type: ActionType
    summary: str
    payload: dict[str, Any]
    status: Literal["pending", "confirmed", "declined", "expired", "failed"]
    result: dict[str, Any] | None = Field(
        description="What the owning service did on confirm, rail notices included; or why "
        "it refused (status failed, nothing changed)"
    )
    expires_at: datetime


class ToolResultCard(ApiModel):
    tool: str
    data: dict[str, Any] = Field(description="Deterministic backend data the answer is based on")


class CoachMessage(ApiModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    mode: Literal["rules", "llm"] | None = Field(description="Who wrote an assistant reply")
    cards: list[ToolResultCard] = []
    proposed_actions: list[PendingAction] = []
    created_at: datetime


class ChatRequest(ApiModel):
    conversation_id: UUID | None = None
    message: str = Field(min_length=1, max_length=4000)


class ChatResponse(ApiModel):
    conversation_id: UUID
    reply: CoachMessage


class AnalyzeRequest(ApiModel):
    scope: Literal["week", "workout", "nutrition", "progress"]
    workout_session_id: UUID | None = None


class Insight(ApiModel):
    reason_code: str
    title: str
    body: str
    severity: Literal["info", "review", "safety"]
    proposed_action: PendingAction | None = None


class Conversation(ApiModel):
    id: UUID
    title: str | None
    updated_at: datetime


class ConversationDetail(Conversation):
    messages: list[CoachMessage]


class CoachStatus(ApiModel):
    ai_available: bool = Field(
        description="The AI coach is configured. Each user still needs ai_coach consent, and "
        "caps apply; otherwise the rules coach answers."
    )
    suggestions: list[str] = Field(description="Questions the rules coach can answer")


class FoodPhotoRequest(ApiModel):
    image_base64: str = Field(max_length=7_000_000)
    media_type: Literal["image/jpeg", "image/png", "image/webp"]


class FoodPhotoSuggestion(ApiModel):
    name: str
    estimated_grams: int = Field(description="Estimated from the photo, never measured")
    matches: list[FoodSummary] = Field(description="Foods to pick from; nothing is logged")


def _action(row: ActionRow) -> PendingAction:
    return PendingAction.model_validate(row, from_attributes=True)


def _message(row: MessageRow, actions: list[ActionRow]) -> CoachMessage:
    return CoachMessage(
        id=row.id,
        role=row.role,
        content=row.content,
        mode=row.mode,
        cards=[ToolResultCard.model_validate(c) for c in row.cards],
        proposed_actions=[_action(a) for a in actions],
        created_at=row.created_at,
    )


def _insight(item: ins.Insight, action: ActionRow | None = None) -> Insight:
    return Insight(
        reason_code=item.reason_code,
        title=item.title,
        body=item.body,
        severity=item.severity,
        proposed_action=_action(action) if action else None,
    )


@router.get("/status", response_model=CoachStatus, summary="Which coach answers, and what to ask")
async def coach_status(settings: SettingsDep) -> CoachStatus:
    ai, suggestions = service.status(settings)
    return CoachStatus(ai_available=ai, suggestions=suggestions)


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Ask the coach",
    description="Questions about diagnosis, medication, crash diets, banned substances or "
    "training through pain get a kind redirect. Changes come back as proposals to confirm.",
)
async def chat(
    body: ChatRequest, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep,
    settings: SettingsDep,
) -> ChatResponse:  # fmt: skip
    await get_rate_limiter().check(
        "coach_chat", str(ctx.user_id), settings.coach_chat_per_hour, 3600
    )
    convo, reply, actions = await service.send(
        session, ctx.user_id, body.conversation_id, body.message, cfg, settings
    )
    return ChatResponse(conversation_id=convo.id, reply=_message(reply, actions))


@router.post("/analyze", response_model=list[Insight], summary="Cross-domain review")
async def analyze(
    body: AnalyzeRequest, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> list[Insight]:
    found = await service.analyze(session, ctx.user_id, body.scope, cfg)
    return [_insight(i, a) for i, a in found]


@router.get(
    "/recommendations",
    response_model=list[Insight],
    summary="Daily action plan",
    description="Insights that need attention first, then today's session, food left and "
    "habit targets. Written by rules, never by the AI.",
)
async def recommendations(ctx: CurrentUser, session: SessionDep, cfg: ScienceDep) -> list[Insight]:
    found, today = await service.recommendations(session, ctx.user_id, cfg)
    urgent = [_insight(i, a) for i, a in found if i.severity != "info"]
    later = [_insight(i, a) for i, a in found if i.severity == "info"]
    return urgent + [_insight(i) for i in today] + later


@router.get("/conversations", response_model=Page[Conversation], summary="Conversations")
async def list_conversations(
    ctx: CurrentUser, session: SessionDep, cursor: Cursor = None, limit: Limit = 30
) -> Page[Conversation]:
    before = None
    if cursor:
        try:
            at, ident = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            before = (datetime.fromisoformat(at), UUID(ident))
        except (ValueError, TypeError):
            raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None
    rows = await service.list_conversations(session, ctx.user_id, before, limit)
    nxt = None
    if len(rows) > limit:
        last = rows[limit - 1]
        nxt = base64.urlsafe_b64encode(
            json.dumps([last.updated_at.isoformat(), str(last.id)]).encode()
        ).decode()
    return Page[Conversation](
        items=[Conversation.model_validate(r, from_attributes=True) for r in rows[:limit]],
        next_cursor=nxt,
    )


@router.get(
    "/conversations/{conversation_id}", response_model=ConversationDetail, summary="Messages"
)
async def get_conversation(
    conversation_id: UUID, ctx: CurrentUser, session: SessionDep
) -> ConversationDetail:
    convo, messages, actions = await service.conversation_detail(
        session, ctx.user_id, conversation_id
    )
    return ConversationDetail(
        id=convo.id,
        title=convo.title,
        updated_at=convo.updated_at,
        messages=[_message(m, actions.get(m.id, [])) for m in messages],
    )


@router.delete(
    "/conversations/{conversation_id}",
    status_code=204,
    summary="Delete a conversation",
    description="Removes the conversation and its messages for good.",
)
async def delete_conversation(conversation_id: UUID, ctx: CurrentUser, session: SessionDep) -> None:
    await service.delete_conversation(session, ctx.user_id, conversation_id)


@router.get(
    "/actions", response_model=list[PendingAction], summary="Proposals awaiting my decision"
)
async def list_actions(ctx: CurrentUser, session: SessionDep) -> list[PendingAction]:
    return [_action(a) for a in await service.list_actions(session, ctx.user_id)]


@router.post(
    "/actions/{action_id}/confirm",
    response_model=PendingAction,
    summary="Confirm a proposal (safety rails are re-checked here)",
    description="Runs the same service as doing it by hand, so every rail applies again. "
    "If the service refuses, the status is `failed`, nothing changes and `result` says why.",
)
async def confirm_action(
    action_id: UUID, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> PendingAction:
    return _action(await service.decide(session, ctx.user_id, action_id, True, cfg))


@router.post(
    "/actions/{action_id}/decline", response_model=PendingAction, summary="Decline a proposal"
)
async def decline_action(
    action_id: UUID, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> PendingAction:
    return _action(await service.decide(session, ctx.user_id, action_id, False, cfg))


@router.post(
    "/food-photo",
    response_model=list[FoodPhotoSuggestion],
    summary="Suggest foods from a meal photo (AI coach only)",
    description="Nothing is logged and the photo is not stored. Pick foods from the matches "
    "and log them as usual. Returns 503 when the AI coach is unavailable.",
)
async def food_photo(
    body: FoodPhotoRequest, ctx: CurrentUser, session: SessionDep, settings: SettingsDep
) -> list[FoodPhotoSuggestion]:
    found = await service.food_photo(
        session, ctx.user_id, body.image_base64, body.media_type, settings
    )
    return [FoodPhotoSuggestion(name=n, estimated_grams=g, matches=m) for n, g, m in found]
