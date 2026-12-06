"""HTTP surface of the AI coach. Implemented in M8.

This router only declares the contract. LLM orchestration lives in `app/coach/` (ADR 0008)
and nothing else in the app may depend on it: the tracker, calculators and food logger
work with the coach switched off (rule 2).
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import Field

from app.common.schemas import ApiModel, Cursor, Limit, Page
from app.deps import current_user
from app.errors import ErrorResponse, planned

M = "M8"
router = APIRouter(prefix="/coach", tags=["coach"], dependencies=[Depends(current_user)])

ActionType = Literal[
    "workout_change", "calorie_target", "meal_plan", "exercise_swap", "maintenance_adjust"
]
COACH_OFF: dict[int | str, dict[str, Any]] = {
    503: {"model": ErrorResponse, "description": "Coach disabled or unavailable"}
}


class PendingAction(ApiModel):
    id: UUID
    action_type: ActionType
    summary: str
    payload: dict[str, Any]
    status: Literal["pending", "confirmed", "declined", "expired"]
    expires_at: datetime


class ToolResultCard(ApiModel):
    tool: str
    data: dict[str, Any] = Field(description="Deterministic backend data the answer is based on")


class CoachMessage(ApiModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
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


@router.post("/chat", response_model=ChatResponse, summary="Ask the coach", responses=COACH_OFF)
async def chat(body: ChatRequest) -> ChatResponse:
    planned(M)


@router.post(
    "/analyze", response_model=list[Insight], summary="Cross-domain review", responses=COACH_OFF
)
async def analyze(body: AnalyzeRequest) -> list[Insight]:
    planned(M)


@router.get("/recommendations", response_model=list[Insight], summary="Daily action plan")
async def recommendations() -> list[Insight]:
    planned(M)


@router.get("/conversations", response_model=Page[Conversation], summary="Conversations")
async def list_conversations(cursor: Cursor = None, limit: Limit = 30) -> Page[Conversation]:
    planned(M)


@router.get(
    "/conversations/{conversation_id}", response_model=ConversationDetail, summary="Messages"
)
async def get_conversation(conversation_id: UUID) -> ConversationDetail:
    planned(M)


@router.delete("/conversations/{conversation_id}", status_code=204, summary="Delete a conversation")
async def delete_conversation(conversation_id: UUID) -> None:
    planned(M)


@router.get(
    "/actions", response_model=list[PendingAction], summary="Proposals awaiting my decision"
)
async def list_actions() -> list[PendingAction]:
    planned(M)


@router.post(
    "/actions/{action_id}/confirm",
    response_model=PendingAction,
    summary="Confirm a proposal (safety rails are re-checked here)",
)
async def confirm_action(action_id: UUID) -> PendingAction:
    planned(M)


@router.post(
    "/actions/{action_id}/decline", response_model=PendingAction, summary="Decline a proposal"
)
async def decline_action(action_id: UUID) -> PendingAction:
    planned(M)
