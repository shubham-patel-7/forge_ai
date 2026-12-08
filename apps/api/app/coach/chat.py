"""One coach turn: refusal screen, then the AI coach when allowed, else the rules coach.

The AI path is bounded (tool rounds), checked (every number against tool results) and
falls back to the rules answer on any failure, so a reply always comes back.
"""

import hashlib
import json
import logging
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic import ValidationError

from app.coach import guard, prompts, rules_chat, safety, tools, validator
from app.coach.llm import ClaudeClient, LLMClient, LLMError
from app.coach.tools import ToolContext
from app.config import Settings
from app.errors import ApiError

log = logging.getLogger(__name__)


@dataclass
class Turn:
    text: str
    cards: list[dict[str, Any]]
    mode: str  # rules | llm
    audit_kind: str  # chat | refusal | validator_fallback | llm_unavailable
    version: str
    model: str | None = None
    tokens: tuple[int, int, int, int] = (0, 0, 0, 0)
    cost: Decimal | None = None
    detail: dict[str, Any] = field(default_factory=dict)


def digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, default=str).encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def make_client(settings: Settings) -> LLMClient:
    """The real adapter. Tests replace this function with one returning a FakeClient."""
    assert settings.anthropic_api_key
    return ClaudeClient(settings.anthropic_api_key, settings.coach_model, settings.coach_effort)


async def _rules(tc: ToolContext, message: str, kind: str, detail: dict[str, Any]) -> Turn:
    reply = await rules_chat.answer(tc, message)
    return Turn(reply.text, reply.cards, "rules", kind, rules_chat.RULES_VERSION,
                detail={"intent": reply.intent} | detail)  # fmt: skip


async def _llm(
    tc: ToolContext,
    client: LLMClient,
    settings: Settings,
    message: str,
    history: list[dict[str, str]],
) -> Turn:
    messages: list[dict[str, Any]] = [*history, {"role": "user", "content": message}]
    schemas = [t.schema() for t in tools.TOOLS.values()]
    cards: list[dict[str, Any]] = []
    used = [0, 0, 0, 0]
    for _ in range(settings.coach_max_tool_rounds + 1):
        resp = await client.complete(prompts.SYSTEM, messages, schemas)
        for i, n in enumerate(
            (resp.input_tokens, resp.output_tokens, resp.cache_read_tokens, resp.cache_write_tokens)
        ):
            used[i] += n
        if not resp.tool_calls:
            break
        messages.append({"role": "assistant", "content": resp.raw})
        results: list[dict[str, Any]] = []
        for call in resp.tool_calls:
            try:
                data = await tools.call(tc, call.name, call.input)
                cards.append({"tool": call.name, "data": data})
                results.append(
                    {"type": "tool_result", "tool_use_id": call.id,
                     "content": prompts.tool_data(data)}
                )  # fmt: skip
            except (ApiError, ValidationError) as exc:
                text = exc.message if isinstance(exc, ApiError) else "Invalid arguments."
                results.append(
                    {"type": "tool_result", "tool_use_id": call.id, "content": text,
                     "is_error": True}
                )  # fmt: skip
        messages.append({"role": "user", "content": results})
    else:
        raise LLMError("too_many_tool_rounds")
    tokens = (used[0], used[1], used[2], used[3])
    return Turn(
        resp.text.strip(), cards, "llm", "chat", prompts.PROMPT_VERSION, client.model, tokens,
        guard.cost_usd(settings, tokens),
    )  # fmt: skip


async def turn(
    tc: ToolContext,
    settings: Settings,
    message: str,
    history: list[dict[str, str]],
) -> Turn:
    if refusal := safety.screen(message):
        return Turn(refusal.text, [], "rules", "refusal", safety.REFUSAL_VERSION,
                    detail={"code": refusal.code})  # fmt: skip
    if reason := await guard.blocked(tc.session, tc.user_id, settings):
        return await _rules(tc, message, "chat", {"llm": reason})
    client = make_client(settings)
    savepoint = await tc.session.begin_nested()
    try:
        result = await _llm(tc, client, settings, message, history)
    except LLMError as exc:
        await savepoint.rollback()  # drop any proposal the failed turn made
        tc.proposals.clear()
        guard.BREAKER.failed()
        log.warning("coach LLM failed: %s", exc)
        return await _rules(tc, message, "llm_unavailable", {"error": str(exc)})
    guard.BREAKER.succeeded()
    sources = [c["data"] for c in result.cards] + [message]
    if not result.text or (bad := validator.check(result.text, sources)):
        await savepoint.rollback()
        tc.proposals.clear()
        fallback = await _rules(
            tc, message, "validator_fallback",
            {"unsupported_numbers": bad if result.text else [], "llm_cost": str(result.cost)},
        )  # fmt: skip
        fallback.model, fallback.tokens, fallback.cost = result.model, result.tokens, result.cost
        return fallback
    await savepoint.commit()
    result.detail = {
        "validator": validator.VALIDATOR_VERSION,
        "tools": [c["tool"] for c in result.cards],
    }
    return result
