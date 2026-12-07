"""When the AI coach may run (SRS COA-6): switch, key, price, consent, caps, breaker.

Any "no" means the rules coach answers instead. Nothing here ever raises to the user.
"""

import time
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.time import utcnow
from app.config import Settings
from app.db.models import CoachMessage, Consent


class Breaker:
    """Opens after repeated provider failures and stays open for a cool-down.

    shortcut: per process, not shared between API workers; move to Redis if we run many.
    """

    def __init__(self, failures: int = 3, cooldown_s: float = 300) -> None:
        self.failures, self.cooldown_s = failures, cooldown_s
        self._count, self._open_until = 0, 0.0

    def is_open(self) -> bool:
        return time.monotonic() < self._open_until

    def failed(self) -> None:
        self._count += 1
        if self._count >= self.failures:
            self._open_until, self._count = time.monotonic() + self.cooldown_s, 0

    def succeeded(self) -> None:
        self._count = 0


BREAKER = Breaker()


def configured(settings: Settings) -> bool:
    """The AI path can run at all: switched on, a key, a cap above 0 and a known price."""
    return bool(
        settings.coach_llm_enabled
        and settings.anthropic_api_key
        and settings.coach_llm_monthly_cap_usd > 0
        and settings.coach_model in settings.coach_prices
    )


def cost_usd(settings: Settings, tokens: tuple[int, int, int, int]) -> Decimal:
    """(input, output, cache read, cache write) tokens priced per million."""
    prices = settings.coach_prices[settings.coach_model]
    return Decimal(str(round(sum(t * p for t, p in zip(tokens, prices, strict=True)) / 1e6, 6)))


async def has_consent(session: AsyncSession, user_id: UUID) -> bool:
    granted = await session.scalar(
        select(Consent.granted)
        .where(Consent.user_id == user_id, Consent.purpose == "ai_coach")
        .order_by(Consent.recorded_at.desc())
        .limit(1)
    )
    return bool(granted)


async def blocked(session: AsyncSession, user_id: UUID, settings: Settings) -> str | None:
    """Why the AI coach can't answer this user now, or None when it can."""
    if not configured(settings):
        return "off"
    if BREAKER.is_open():
        return "breaker_open"
    if not await has_consent(session, user_id):
        return "no_consent"
    now = utcnow()
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    spent = await session.scalar(
        select(func.coalesce(func.sum(CoachMessage.cost_usd), 0)).where(
            CoachMessage.created_at >= month
        )
    )
    if float(spent or 0) >= settings.coach_llm_monthly_cap_usd:
        return "monthly_cap"
    count, today_cost = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(CoachMessage.cost_usd), 0)).where(
                CoachMessage.user_id == user_id,
                CoachMessage.cost_usd.is_not(None),  # every reply the model was paid for
                CoachMessage.created_at >= now - timedelta(days=1),
            )
        )
    ).one()
    if count >= settings.coach_user_daily_llm_messages:
        return "user_daily_messages"
    if float(today_cost or 0) >= settings.coach_user_daily_cost_usd:
        return "user_daily_cost"
    return None
