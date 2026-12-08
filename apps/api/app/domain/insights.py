"""Cross-domain insight rules for the coach (build plan M8).

The master PRD §16 is not in the repo, so these rules are drafts written from the science
spec and listed in docs/coach-examples.md. Facts come from the other engines (maintenance,
progression, readiness, logs); every threshold is in `science_defaults.yaml → coach`.
Pure and deterministic, and the text is a template: no LLM ever writes it.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from app.domain.science_config import ScienceDefaults

ENGINE_VERSION = "insights-1"

Severity = Literal["safety", "review", "info"]
Proposal = Literal["slower_loss", "maintenance_adjust"]
_ORDER: dict[str, int] = {"safety": 0, "review": 1, "info": 2}

_MISSING = {
    "window_too_short": "a couple more weeks of logs",
    "too_few_complete_days": "more days marked complete in the food log",
    "too_few_weigh_ins": "at least 4 weigh-ins a week",
}


@dataclass(frozen=True, slots=True)
class Facts:
    today: date
    goal_type: str | None = None
    fast_loss: bool = False  # maintenance engine flag (science spec §2.2)
    e1rm: Mapping[str, Sequence[tuple[date, float]]] = field(default_factory=dict)
    protein_days: Sequence[tuple[float, float]] = ()  # (eaten g, target g), complete days
    maintenance_reason: str | None = None  # why there is no estimate yet
    maintenance_proposed: bool = False
    readiness_recent: Sequence[str] = ()  # oldest first, today last
    today_intensity: str | None = None
    planned_so_far: int = 0  # planned sessions this week up to yesterday
    done_so_far: int = 0
    plateaued: Sequence[str] = ()  # lift names whose latest recommendation is a plateau
    short_sleep: bool = False


@dataclass(frozen=True, slots=True)
class Insight:
    reason_code: str
    severity: Severity
    title: str
    body: str
    proposes: Proposal | None = None


def strength_change_pct(
    points: Sequence[tuple[date, float]], today: date, cfg: ScienceDefaults
) -> float | None:
    """Percent change from the first two to the last two e1RMs in the window, or None."""
    since = today - timedelta(days=int(cfg.coach_number("strength_window_days")))
    values = [v for d, v in sorted(points) if since <= d <= today]
    if len(values) < cfg.coach_number("strength_min_points"):
        return None
    first, last = sum(values[:2]) / 2, sum(values[-2:]) / 2
    return (last - first) / first * 100


def _names(items: Sequence[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def evaluate(facts: Facts, cfg: ScienceDefaults) -> list[Insight]:
    found: list[Insight] = []
    slower: Proposal | None = "slower_loss" if facts.goal_type == "fat_loss" else None

    if facts.fast_loss:
        drop = cfg.coach_number("strength_drop_pct")
        falling = sorted(
            name
            for name, points in facts.e1rm.items()
            if (c := strength_change_pct(points, facts.today, cfg)) is not None and c <= -drop
        )
        if len(falling) >= cfg.coach_number("strength_drop_lifts"):
            found.append(
                Insight(
                    "fast_loss_and_strength_drop",
                    "safety",
                    "Losing fast and getting weaker",
                    f"Your weight trend is falling faster than the safe rate and your estimated "
                    f"strength on {_names(falling)} is down. That pattern usually means too big "
                    "a deficit. Consider a slower rate, and talk to a professional if you feel "
                    "unwell.",
                    slower,
                )
            )
        else:
            found.append(
                Insight(
                    "fast_loss",
                    "review",
                    "Losing faster than planned",
                    "Your weight trend is falling faster than the safe rate for two weeks. A "
                    "slower rate protects muscle and is easier to keep up.",
                    slower,
                )
            )

    if facts.maintenance_proposed:
        found.append(
            Insight(
                "maintenance_proposal",
                "review",
                "New maintenance estimate",
                "Your logs suggest a different maintenance. Review the change before it applies.",
                "maintenance_adjust",
            )
        )

    if facts.readiness_recent and facts.today_intensity == "heavy":
        n = int(cfg.coach_number("poor_readiness_days"))
        recent = list(facts.readiness_recent)[-n:]
        if len(recent) == n and all(r == "poor" for r in recent):
            found.append(
                Insight(
                    "poor_readiness_heavy_day",
                    "review",
                    "Heavy day after a rough stretch",
                    f"Readiness has been low for {n} days and today is a heavy day. Sets are "
                    "already trimmed; keep effort easy and stop if anything hurts.",
                )
            )

    low_days = sum(
        1 for eaten, target in facts.protein_days
        if eaten < target * cfg.coach_number("protein_low_pct") / 100
    )  # fmt: skip
    if low_days >= cfg.coach_number("protein_low_days"):
        found.append(
            Insight(
                "protein_low",
                "info",
                "Protein is running low",
                f"Protein was under target on {low_days} of the last {len(facts.protein_days)} "
                "complete days. A protein source at each meal is the easiest fix.",
            )
        )

    if facts.maintenance_reason in _MISSING:
        found.append(
            Insight(
                "maintenance_needs_data",
                "info",
                "Not enough data for your maintenance yet",
                f"To estimate maintenance from your own logs, the app needs "
                f"{_MISSING[facts.maintenance_reason]}.",
            )
        )

    missed = facts.planned_so_far - facts.done_so_far
    if missed >= cfg.coach_number("missed_sessions"):
        found.append(
            Insight(
                "missed_sessions",
                "info",
                "A busy week",
                f"{missed} planned sessions were missed this week. Consistency beats "
                "perfection: a short session still counts.",
            )
        )

    if facts.plateaued:
        found.append(
            Insight(
                "plateau",
                "info",
                "A lift has stalled",
                f"{_names(sorted(facts.plateaued))} has not moved for a few sessions. Check "
                "sleep and effort logging; a lighter week or a variation can restart progress.",
            )
        )

    if facts.short_sleep:
        found.append(
            Insight(
                "short_sleep",
                "info",
                "Short nights",
                "Several recent nights were short. 7-9 hours helps recovery and appetite.",
            )
        )

    return sorted(found, key=lambda i: _ORDER[i.severity])
