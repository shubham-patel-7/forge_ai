"""Adaptive maintenance from logged intake and weight (science spec §6.1, §7).

observed TDEE = average intake on complete days - weight change per day x 7700.

Weight change per day comes from the smoothed trend's change across the window once the
trend has `trend_warmup_days` of weigh-ins before the window. Before that (a new user) the
trend still lags and starts from one noisy reading, so the least-squares slope of the
window's raw weigh-ins is used instead.

Only complete, plausible, non-travel/illness days count; the window skips the settling
days after a target change; the observed figure is blended with the formula until the
window is long enough; one change is capped and is always a proposal for the user.
Pure and deterministic: the same logs give the same estimate.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from app.domain.science_config import ScienceDefaults

ENGINE_VERSION = "maintenance-2"
TREND_FORMULA = ("ewma_daily", "1")

Status = Literal["insufficient_data", "proposed", "no_change"]
Reason = Literal["window_too_short", "too_few_complete_days", "too_few_weigh_ins"]


@dataclass(frozen=True, slots=True)
class Day:
    local_date: date
    intake_kcal: float | None
    complete: bool
    excluded: bool = False  # travel or illness, flagged by the user


@dataclass(frozen=True, slots=True)
class Inputs:
    days: Sequence[Day]
    weigh_ins: Sequence[tuple[date, float]]
    formula_tdee: float
    base_maintenance: float  # the maintenance the current target was built on
    today: date
    last_change: date | None = None


@dataclass(frozen=True, slots=True)
class Estimate:
    status: Status
    reason: Reason | None
    window_start: date
    window_end: date
    observed_tdee: float | None = None
    blended_tdee: float | None = None
    blend_weight: float | None = None
    proposed_change_pct: float | None = None
    complete_share: float | None = None
    weigh_ins_per_week: float | None = None
    excluded_days: int = 0
    flags: tuple[str, ...] = field(default_factory=tuple)


def trend(
    weigh_ins: Sequence[tuple[date, float]], cfg: ScienceDefaults
) -> list[tuple[date, float]]:
    """Exponentially smoothed weight. A gap of n days counts as n daily steps toward the reading."""
    alpha = cfg.nut("trend_alpha")
    out: list[tuple[date, float]] = []
    for day, weight in sorted(weigh_ins):
        if not out:
            out.append((day, weight))
            continue
        last_day, last = out[-1]
        step = 1 - (1 - alpha) ** max((day - last_day).days, 1)
        out.append((day, last + step * (weight - last)))
    return out


def _at(points: Sequence[tuple[date, float]], on: date) -> float | None:
    """Trend on a date: the last smoothed value on or before it."""
    found = None
    for day, value in points:
        if day > on:
            break
        found = value
    return found


def _slope(weigh_ins: Sequence[tuple[date, float]]) -> float:
    """kg per day: least-squares line through raw weigh-ins. No smoothing, so no lag."""
    origin = min(d for d, _ in weigh_ins)
    xs = [(d - origin).days for d, _ in weigh_ins]
    ys = [w for _, w in weigh_ins]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    spread = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / spread if spread else 0.0


def _fast_loss(points: Sequence[tuple[date, float]], end: date, cfg: ScienceDefaults) -> bool:
    weeks = int(cfg.rail("observed_loss_flag_consecutive_weeks"))
    limit = cfg.rail("observed_loss_flag_pct_bw_per_week")
    values = [_at(points, end - timedelta(days=7 * i)) for i in range(weeks + 1)]
    if any(v is None for v in values):
        return False
    rates = [(values[i + 1] - values[i]) / values[i + 1] * 100 for i in range(weeks)]  # type: ignore[operator]
    return all(r > limit for r in rates)


def estimate(inp: Inputs, cfg: ScienceDefaults) -> Estimate:
    end = inp.today - timedelta(days=1)  # today is still being logged
    start = end - timedelta(days=int(cfg.nut("maintenance_max_days")) - 1)
    history = [d.local_date for d in inp.days] + [d for d, _ in inp.weigh_ins]
    if history:  # a new user's window starts at their first log
        start = max(start, min(history))
    if inp.last_change is not None:
        start = max(
            start, inp.last_change + timedelta(days=int(cfg.nut("maintenance_settle_days")))
        )
    start = min(start, end)  # a goal set today (or a recent change) must not invert the window
    length = (end - start).days + 1
    if length < cfg.nut("maintenance_min_days"):
        return Estimate("insufficient_data", "window_too_short", start, end)

    in_window = [d for d in inp.days if start <= d.local_date <= end]
    excluded = {d.local_date for d in in_window if d.excluded}
    low, high = cfg.nut("intake_plausible_min_kcal"), cfg.nut("intake_plausible_max_kcal")
    usable = [
        d.intake_kcal
        for d in in_window
        if d.complete
        and not d.excluded
        and d.intake_kcal is not None
        and low <= d.intake_kcal <= high
    ]
    counted = length - len(excluded)
    share = len(usable) / counted if counted else 0.0
    weighed = [(d, w) for d, w in inp.weigh_ins if start <= d <= end]
    per_week = len(weighed) / (length / 7)
    quality = {"complete_share": round(share, 3), "weigh_ins_per_week": round(per_week, 2),
               "excluded_days": len(excluded)}  # fmt: skip
    if share < cfg.nut("maintenance_complete_share"):
        return Estimate("insufficient_data", "too_few_complete_days", start, end, **quality)  # type: ignore[arg-type]
    if per_week < cfg.nut("maintenance_weigh_ins_per_week"):
        return Estimate("insufficient_data", "too_few_weigh_ins", start, end, **quality)  # type: ignore[arg-type]

    points = trend([(d, w) for d, w in inp.weigh_ins if d <= end], cfg)
    first, last = min(d for d, _ in weighed), max(d for d, _ in weighed)
    weighed_before = (first - min(d for d, _ in inp.weigh_ins)).days
    if weighed_before >= cfg.nut("trend_warmup_days"):
        # A warmed-up trend lags equally at both ends, and its history damps scale noise.
        t0, t1 = _at(points, first), _at(points, last)
        assert t0 is not None and t1 is not None  # both dates are weigh-ins
        change_per_day = (t1 - t0) / max((last - first).days, 1)
    else:
        change_per_day = _slope(weighed)
    observed = sum(usable) / len(usable) - change_per_day * cfg.nut("kcal_per_kg_body_mass")

    # Half observed at the minimum window, all observed at full trust.
    least, full = cfg.nut("maintenance_min_days"), cfg.nut("maintenance_full_trust_days")
    weight = min(1.0, 0.5 + 0.5 * (length - least) / (full - least))
    blended = weight * observed + (1 - weight) * inp.formula_tdee
    cap = cfg.nut("maintenance_max_change_pct")
    change = max(-cap, min(cap, (blended - inp.base_maintenance) / inp.base_maintenance * 100))
    status: Status = (
        "proposed" if abs(change) >= cfg.nut("maintenance_min_change_pct") else "no_change"
    )
    flags = ("fast_loss",) if _fast_loss(points, end, cfg) else ()
    return Estimate(
        status,
        None,
        start,
        end,
        observed_tdee=round(observed, 1),
        blended_tdee=round(blended, 1),
        blend_weight=round(weight, 3),
        proposed_change_pct=round(change, 2),
        flags=flags,
        **quality,  # type: ignore[arg-type]
    )
