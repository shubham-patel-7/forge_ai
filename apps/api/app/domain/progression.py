"""Progressive overload, records and readiness. Pure: no database, network or LLM.

Build plan §5.4 and science spec §4 / §4.2. Rules that never bend:
- no increase unless every prescribed working set was completed at the top of the range
  (linear: at the target reps) at acceptable effort;
- no recommendation without data; a pain flag blocks any increase;
- warm-up sets never count; no suggested load jump beyond the safety rail;
- a deload is a flag the person can accept, never an automatic change.
Every number comes from `science_defaults.yaml` (`progression`, `training`, `safety_rails`).
"""

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from statistics import mean

from app.domain.science_config import ScienceDefaults

ENGINE_VERSION = "progression-1"
E1RM_FORMULA = ("epley_rir", "1")

WORKING = frozenset({"working", "drop", "failure"})
MAIN_PATTERNS = frozenset(
    {"horizontal_push", "vertical_push", "horizontal_pull", "vertical_pull"}
    | {"squat", "hinge", "lunge", "hip_thrust"}
)
ISOLATION_PATTERNS = frozenset(
    {"knee_flexion", "knee_extension", "calf", "elbow_flexion", "elbow_extension"}
    | {"shoulder_isolation"}
)
LOWER_PATTERNS = frozenset({"squat", "hinge", "lunge", "hip_thrust", "knee_flexion"}) | {
    "knee_extension",
    "calf",
}

Evidence = tuple[tuple[str, float | int | str | None], ...]


@dataclass(frozen=True)
class Target:
    """What a session prescribed (the snapshot taken at start)."""

    sets: int | None = None
    rep_min: int | None = None
    rep_max: int | None = None
    rir_target: float | None = None
    duration_s: int | None = None
    distance_m: float | None = None
    contacts: int | None = None


@dataclass(frozen=True)
class LoggedSet:
    set_type: str = "working"
    status: str = "completed"
    reps: int | None = None
    load_kg: float | None = None
    rir: float | None = None
    duration_s: int | None = None
    distance_m: float | None = None
    time_s: float | None = None
    contacts: int | None = None
    height_cm: float | None = None
    avg_hr: int | None = None
    assist_kg: float | None = None
    pain: bool = False


@dataclass(frozen=True)
class Outing:
    """One past session of one exercise, oldest first in a history."""

    local_date: date
    target: Target
    sets: tuple[LoggedSet, ...]
    pain: bool = False
    skipped: bool = False
    readiness: str = "unknown"


@dataclass(frozen=True)
class Lift:
    modality: str
    pattern: str
    uses_dumbbells: bool = False
    quality: bool = False  # speed/power slot: no RIR, stop when output drops


@dataclass(frozen=True)
class Context:
    experience: str = "intermediate"
    next_deload: bool = False
    next_target: Target | None = None


@dataclass(frozen=True)
class Recommendation:
    action: str
    reason_code: str
    method: str
    confidence: str
    new_load_kg: float | None = None
    new_reps: int | None = None
    new_sets: int | None = None
    new_duration_s: int | None = None
    evidence: Evidence = field(default_factory=tuple)


@dataclass(frozen=True)
class Record:
    record_type: str
    value: float
    confidence: str
    set_index: int
    distance_m: float | None = None

    @property
    def key(self) -> str:
        return record_key(self.record_type, self.distance_m)


def record_key(record_type: str, distance_m: float | None = None) -> str:
    return f"{record_type}:{distance_m:g}" if distance_m is not None else record_type


# --- readable reasons ------------------------------------------------------------------------

REASONS: dict[str, str] = {
    "insufficient_data": "Not enough logged sessions yet. "
    "Log this exercise once to get a suggestion.",
    "blocked_pain": "You flagged pain last time, so the load stays at {load} kg. "
    "See a clinician if the pain keeps coming back.",
    "planned_deload": "Next week is a planned lighter week: keep {load} kg and do {new_sets} sets.",
    "performance_drop": "Performance dropped over the last {sessions} sessions while recovery was "
    "poor. Consider a lighter week; it is your choice.",
    "top_of_range": "All {sets_at_top} sets reached {rep_max} reps at a good effort. "
    "Next time: {new_load} kg for {new_reps} reps.",
    "linear_success": "All sets done at the target reps. Next time: {new_load} kg.",
    "rir_easy": "Every set felt easier than planned (about {avg_rir} reps left). "
    "Next time: {new_load} kg.",
    "rir_on_target": "Effort was on target. Stay at {load} kg.",
    "rir_too_hard": "Sets were harder than planned (about {avg_rir} reps left). "
    "Next time: {new_load} kg.",
    "top_of_range_too_hard": "You reached the top of the range, but close to failure. "
    "Repeat {load} kg until it feels easier.",
    "build_reps": "Stay at {load} kg and aim for {new_reps} reps on every set.",
    "missed_sets": "{done} of {needed} sets were completed. Repeat the same work{at_load}.",
    "below_range": "Some sets fell below {rep_min} reps. Repeat the same work{at_load}.",
    "missed_twice": "{sessions} sessions in a row below the target at {load} kg. "
    "Next time: {new_load} kg.",
    "step_exceeds_rail": "The next weight up would be more than a {rail}% jump. "
    "Stay at {load} kg and build to {new_reps} reps first.",
    "plateau": "No progress for {sessions} sessions at {load} kg. Check effort logging, sleep, "
    "food and weekly volume before changing the plan.",
    "harder_variation": "All sets reached {rep_max} reps. Move to a harder variation or add load.",
    "less_assistance": "All sets reached {rep_max} reps. Next time: {new_assist_kg} kg of "
    "assistance.",
    "output_drop": "Output dropped by {drop_pct}% after {new_sets} good efforts. Stop there next "
    "time.",
    "match_best": "Keep the same distance and effort. Best time so far: {best_time_s} s.",
    "keep_quality": "Keep the same distance and effort. Log times to track speed.",
    "add_contacts": "All sets done well. Next time: {new_reps} contacts per set.",
    "contacts_cap": "You are at the ground-contact limit for one session. Keep the same volume.",
    "zone2_build": "Next time: {new_minutes} minutes at an easy, conversational pace.",
    "zone2_max_duration": "You are at the planned easy-session length. Keep it conversational.",
    "below_target_duration": "Shorter than planned last time. Repeat the same duration.",
    "tracked_only": "This exercise is tracked, not progressed automatically.",
    "no_target": "No rep target to progress against. Follow the plan for this exercise.",
    "no_load": "Log the weight to get a suggestion.",
}
REASON_CODES = frozenset(REASONS)


def explain(rec: Recommendation) -> str:
    """The person-facing reason, from fixed templates only (never free LLM text)."""
    fields: dict[str, object] = {k: _fmt(v) for k, v in rec.evidence}
    fields |= {
        "new_load": _fmt(rec.new_load_kg),
        "new_reps": _fmt(rec.new_reps),
        "new_sets": _fmt(rec.new_sets),
        "new_minutes": _fmt(round(rec.new_duration_s / 60) if rec.new_duration_s else None),
    }
    fields["at_load"] = f" at {fields['load']} kg" if fields.get("load") is not None else ""
    return REASONS[rec.reason_code].format(**fields)


def _fmt(value: object) -> object:
    return f"{value:g}" if isinstance(value, float) else value


# --- helpers ---------------------------------------------------------------------------------


def working(outing: Outing) -> tuple[LoggedSet, ...]:
    """Completed working sets. Warm-ups and unfinished sets never count."""
    return tuple(s for s in outing.sets if s.set_type in WORKING and s.status == "completed")


def is_hard_set(s: LoggedSet, cfg: ScienceDefaults) -> bool:
    """A working set within about 0-4 RIR. Unlogged effort counts (analytics says so)."""
    done = s.set_type in WORKING and s.status == "completed"
    return done and (s.rir is None or s.rir <= cfg.prog("hard_set_max_rir"))


def e1rm(
    load: float | None, reps: int | None, rir: float | None, cfg: ScienceDefaults
) -> tuple[float, str] | None:
    """Epley, with reps + RIR when RIR is logged. Low confidence above the rep cap."""
    if not load or not reps or reps < 1:
        return None
    value = load * (1 + (reps + (rir or 0)) / cfg.prog("epley_divisor"))
    confidence = "low" if reps > cfg.prog("e1rm_max_reps") else "high"
    return round(value, 1), confidence


def _round(load: float, cfg: ScienceDefaults) -> float:
    step = cfg.prog("load_rounding_kg")
    return round(round(load / step) * step, 2)


def _step(lift: Lift, cfg: ScienceDefaults) -> float:
    if lift.uses_dumbbells:
        return cfg.prog("increment_dumbbell_kg")
    lower = lift.pattern in LOWER_PATTERNS
    return cfg.prog("increment_lower_kg" if lower else "increment_upper_kg")


def _top_load(sets: Sequence[LoggedSet]) -> float | None:
    loads = [s.load_kg for s in sets if s.load_kg is not None]
    return max(loads) if loads else None


def _performance(lift: Lift, outing: Outing, cfg: ScienceDefaults) -> float | None:
    """One number per session, higher is better, for spotting a falling trend."""
    done = working(outing)
    if lift.modality == "load_reps":
        values = [e1rm(s.load_kg, s.reps, s.rir, cfg) for s in done]
        return max((v[0] for v in values if v), default=None)
    if lift.modality in ("bodyweight_reps", "assisted_reps"):
        return float(sum(s.reps or 0 for s in done)) or None
    if lift.modality == "distance_time":
        times = [s.time_s for s in done if s.time_s]
        return -min(times) if times else None
    if lift.modality == "jump":
        heights = [s.height_cm for s in done if s.height_cm]
        return max(heights) if heights else None
    return None


def _falling(lift: Lift, history: Sequence[Outing], cfg: ScienceDefaults) -> bool:
    n = int(cfg.prog("deload_drop_sessions"))
    if len(history) < n + 1:
        return False
    values = [_performance(lift, o, cfg) for o in history[-(n + 1) :]]
    if any(v is None for v in values):
        return False
    pairs = itertools.pairwise(values)
    return all(b < a for a, b in pairs if a is not None and b is not None)


# --- the engine ------------------------------------------------------------------------------


def recommend(
    lift: Lift, history: Sequence[Outing], ctx: Context, cfg: ScienceDefaults
) -> Recommendation:
    """Next-session recommendation for one exercise from its history (oldest first)."""
    usable = [o for o in history if not o.skipped and working(o)]
    method = "modality_specific" if lift.modality != "load_reps" else "double_progression"
    if len(usable) < cfg.prog("min_sessions"):
        return Recommendation("insufficient_data", "insufficient_data", method, "low")
    last = usable[-1]
    done = working(last)
    load = _top_load(done)

    if last.pain or any(s.pain for s in last.sets):
        return Recommendation(
            "blocked_pain",
            "blocked_pain",
            method,
            "high",
            new_load_kg=load,
            evidence=(("load", load),),
        )
    if ctx.next_deload:
        planned = ctx.next_target.sets if ctx.next_target and ctx.next_target.sets else None
        sets = planned or max(1, round(len(done) * cfg.training_number("deload_volume_multiplier")))
        return Recommendation(
            "change_sets",
            "planned_deload",
            method,
            "high",
            new_load_kg=load,
            new_sets=sets,
            evidence=(("load", load),),
        )
    readiness_poor = any(
        o.readiness == "poor" for o in usable[-int(cfg.prog("deload_drop_sessions")) :]
    )
    if readiness_poor and _falling(lift, usable, cfg):
        n = int(cfg.prog("deload_drop_sessions"))
        trend = tuple(
            (f"session_{i + 1}", _performance(lift, o, cfg))
            for i, o in enumerate(usable[-(n + 1) :])
        )
        return Recommendation(
            "deload_flag",
            "performance_drop",
            method,
            "medium",
            new_load_kg=load,
            evidence=(("sessions", n), *trend),
        )

    if lift.modality == "load_reps":
        return _loaded(lift, usable, ctx, cfg)
    if lift.modality in ("bodyweight_reps", "assisted_reps"):
        return _bodyweight(lift, last, cfg)
    if lift.modality == "distance_time" and lift.quality:
        return _sprint(last, cfg)
    if lift.modality == "jump":
        return _jump(last, ctx, cfg)
    if lift.modality == "cardio_zone":
        return _zone2(last, cfg)
    return Recommendation("hold", "tracked_only", method, "high")


def _misses(target: Target, done: Sequence[LoggedSet]) -> tuple[str | None, Evidence]:
    needed = target.sets or len(done)
    if len(done) < needed:
        return "missed_sets", (("done", len(done)), ("needed", needed))
    if target.rep_min is not None and any((s.reps or 0) < target.rep_min for s in done):
        return "below_range", (("rep_min", target.rep_min),)
    return None, ()


def _effort_ok(target: Target, done: Sequence[LoggedSet], cfg: ScienceDefaults) -> bool:
    if target.rir_target is None:
        return True
    floor = target.rir_target - cfg.prog("rir_tolerance")
    return all(s.rir is None or s.rir >= floor for s in done)


def _increase(
    lift: Lift,
    load: float,
    target: Target,
    method: str,
    code: str,
    confidence: str,
    evidence: Evidence,
    cfg: ScienceDefaults,
) -> Recommendation:
    rail = cfg.rail("max_single_load_jump_pct")
    new = _round(load + _step(lift, cfg), cfg)
    if (new - load) / load * 100 > rail:
        reps = (target.rep_max or target.rep_min or 0) + int(cfg.prog("beyond_range_reps"))
        return Recommendation(
            "add_reps",
            "step_exceeds_rail",
            method,
            confidence,
            new_load_kg=load,
            new_reps=reps,
            evidence=(("load", load), ("rail", rail)),
        )
    return Recommendation(
        "increase",
        code,
        method,
        confidence,
        new_load_kg=new,
        new_reps=target.rep_min,
        evidence=(("load", load), ("rep_max", target.rep_max), *evidence),
    )


def _loaded(
    lift: Lift, usable: Sequence[Outing], ctx: Context, cfg: ScienceDefaults
) -> Recommendation:
    last = usable[-1]
    target, done = last.target, working(last)
    load = _top_load(done)
    if target.rep_min is None or target.rep_max is None:
        return Recommendation("hold", "no_target", "double_progression", "high", new_load_kg=load)
    if load is None or load <= 0:
        return Recommendation("hold", "no_load", "double_progression", "high")
    confidence = "high" if all(s.rir is not None for s in done) else "medium"
    first = usable[0].local_date
    weeks = (last.local_date - first).days / 7
    if (
        ctx.experience == "beginner"
        and lift.pattern in MAIN_PATTERNS
        and weeks < cfg.prog("linear_weeks")
    ):
        method = "linear"
    elif (
        target.rep_max <= cfg.prog("strength_rep_max")
        and target.rir_target is not None
        and all(s.rir is not None for s in done)
    ):
        method = "rir_based"
    else:
        method = "double_progression"
    base: Evidence = (("load", load),)

    miss, why = _misses(target, done)
    if miss:
        streak = 0
        for o in reversed(usable):
            if _top_load(working(o)) != load or not _misses(o.target, working(o))[0]:
                break
            streak += 1
        if streak >= cfg.prog("misses_before_reduce"):
            new = _round(load * (1 - cfg.prog("reduce_pct") / 100), cfg)
            return Recommendation(
                "reduce",
                "missed_twice",
                method,
                confidence,
                new_load_kg=new,
                evidence=(*base, ("sessions", streak)),
            )
        return Recommendation(
            "hold", miss, method, confidence, new_load_kg=load, evidence=base + why
        )

    if method == "linear":
        if _effort_ok(target, done, cfg):
            return _increase(lift, load, target, method, "linear_success", confidence, (), cfg)
        return Recommendation(
            "hold", "top_of_range_too_hard", method, confidence, new_load_kg=load, evidence=base
        )

    if method == "rir_based":
        assert target.rir_target is not None
        avg = round(mean(float(s.rir or 0) for s in done), 1)
        evidence: Evidence = (("avg_rir", avg),)
        if avg >= target.rir_target + cfg.prog("rir_easy_margin"):
            return _increase(lift, load, target, method, "rir_easy", confidence, evidence, cfg)
        if avg < target.rir_target - cfg.prog("rir_tolerance"):
            new = _round(load - _step(lift, cfg), cfg)
            return Recommendation(
                "reduce",
                "rir_too_hard",
                method,
                confidence,
                new_load_kg=new,
                evidence=base + evidence,
            )
        return Recommendation(
            "hold", "rir_on_target", method, confidence, new_load_kg=load, evidence=base + evidence
        )

    at_top = all((s.reps or 0) >= target.rep_max for s in done)
    if at_top and _effort_ok(target, done, cfg):
        top: Evidence = (("sets_at_top", len(done)),)
        return _increase(lift, load, target, method, "top_of_range", confidence, top, cfg)
    if at_top:
        return Recommendation(
            "hold", "top_of_range_too_hard", method, confidence, new_load_kg=load, evidence=base
        )
    n = int(cfg.prog("plateau_sessions"))
    recent = usable[-n:]
    if len(recent) == n and all(_top_load(working(o)) == load for o in recent):
        totals = [sum(s.reps or 0 for s in working(o)) for o in recent]
        if all(t <= totals[0] for t in totals[1:]):
            return Recommendation(
                "hold",
                "plateau",
                method,
                confidence,
                new_load_kg=load,
                evidence=(*base, ("sessions", n)),
            )
    reps = min(target.rep_max, min(s.reps or 0 for s in done) + 1)
    return Recommendation(
        "add_reps",
        "build_reps",
        method,
        confidence,
        new_load_kg=load,
        new_reps=reps,
        evidence=base,
    )


def _bodyweight(lift: Lift, last: Outing, cfg: ScienceDefaults) -> Recommendation:
    method, target, done = "modality_specific", last.target, working(last)
    if target.rep_min is None or target.rep_max is None:
        return Recommendation("hold", "no_target", method, "high")
    miss, why = _misses(target, done)
    if miss:
        return Recommendation("hold", miss, method, "medium", evidence=why)
    at_top = all((s.reps or 0) >= target.rep_max for s in done)
    if at_top and _effort_ok(target, done, cfg):
        if lift.modality == "assisted_reps":
            assist = max((s.assist_kg or 0 for s in done), default=0.0)
            new_assist = max(0.0, assist - cfg.prog("assist_step_kg"))
            return Recommendation(
                "increase",
                "less_assistance",
                method,
                "medium",
                evidence=(
                    ("rep_max", target.rep_max),
                    ("assist_kg", assist),
                    ("new_assist_kg", new_assist),
                ),
            )
        return Recommendation(
            "increase",
            "harder_variation",
            method,
            "medium",
            evidence=(("rep_max", target.rep_max),),
        )
    reps = min(target.rep_max, min(s.reps or 0 for s in done) + 1)
    return Recommendation(
        "add_reps",
        "build_reps",
        method,
        "medium",
        new_reps=reps,
        evidence=(("load", "bodyweight"),),
    )


def _drop_index(values: Sequence[float], lower_is_better: bool, cfg: ScienceDefaults) -> int | None:
    """Index of the first effort that fell the configured % below the best so far."""
    pct = cfg.training_number("quality_stop_drop_pct")
    best = values[0]
    for i, v in enumerate(values):
        dropped = v >= best * (1 + pct / 100) if lower_is_better else v <= best * (1 - pct / 100)
        if dropped and i > 0:
            return i
        best = min(best, v) if lower_is_better else max(best, v)
    return None


def _sprint(last: Outing, cfg: ScienceDefaults) -> Recommendation:
    method = "modality_specific"
    times = [s.time_s for s in working(last) if s.time_s]
    if len(times) < 2:
        return Recommendation("hold", "keep_quality", method, "medium")
    drop = _drop_index(times, lower_is_better=True, cfg=cfg)
    if drop is not None:
        pct = round((times[drop] / min(times[:drop]) - 1) * 100, 1)
        return Recommendation(
            "change_sets",
            "output_drop",
            method,
            "medium",
            new_sets=drop,
            evidence=(("drop_pct", pct),),
        )
    return Recommendation(
        "hold", "match_best", method, "medium", evidence=(("best_time_s", min(times)),)
    )


def _jump(last: Outing, ctx: Context, cfg: ScienceDefaults) -> Recommendation:
    method, done = "modality_specific", working(last)
    heights = [s.height_cm for s in done if s.height_cm]
    if len(heights) >= 2:
        drop = _drop_index(heights, lower_is_better=False, cfg=cfg)
        if drop is not None:
            pct = round((1 - heights[drop] / max(heights[:drop])) * 100, 1)
            return Recommendation(
                "change_sets",
                "output_drop",
                method,
                "medium",
                new_sets=drop,
                evidence=(("drop_pct", pct),),
            )
    miss, why = _misses(Target(sets=last.target.sets), done)
    if miss:
        return Recommendation("hold", miss, method, "medium", evidence=why)
    per_set = max(s.contacts or 0 for s in done)
    level = ctx.experience if ctx.experience in ("beginner", "advanced") else "intermediate"
    cap = cfg.training_number(f"contacts_cap_{level}")
    new = per_set + int(cfg.prog("contacts_step"))
    if new * len(done) > cap:
        return Recommendation("hold", "contacts_cap", method, "high", evidence=(("cap", cap),))
    return Recommendation(
        "add_reps", "add_contacts", method, "medium", new_reps=new, evidence=(("cap", cap),)
    )


def _zone2(last: Outing, cfg: ScienceDefaults) -> Recommendation:
    method, done = "modality_specific", working(last)
    seconds = sum(s.duration_s or 0 for s in done)
    distance = sum(s.distance_m or 0 for s in done)
    hrs = [s.avg_hr for s in done if s.avg_hr]
    evidence: Evidence = (("duration_s", seconds),)
    if distance and seconds and hrs:  # pace at heart rate, for the trend view
        evidence += (
            ("pace_s_per_km", round(seconds / distance * 1000)),
            ("avg_hr", round(mean(hrs))),
        )
    cap = int(cfg.prog("zone2_max_s"))
    if seconds >= cap:
        return Recommendation("hold", "zone2_max_duration", method, "high", evidence=evidence)
    if seconds < (last.target.duration_s or 0):
        return Recommendation("hold", "below_target_duration", method, "medium", evidence=evidence)
    new = min(cap, seconds + int(cfg.prog("zone2_step_s")))
    return Recommendation(
        "increase", "zone2_build", method, "medium", new_duration_s=new, evidence=evidence
    )


# --- records -----------------------------------------------------------------------------------


def records(
    lift: Lift, sets: Sequence[LoggedSet], best: Mapping[str, float], cfg: ScienceDefaults
) -> list[Record]:
    """New personal records in one session's sets, against the previous bests by `key`.

    `set_index` is the position in `sets`. Low-confidence e1RMs are never records.
    """
    found: dict[str, Record] = {}

    def offer(rec: Record, higher_is_better: bool = True) -> None:
        previous = best.get(rec.key)
        current = found.get(rec.key)

        def better(a: float, b: float) -> bool:
            return a > b if higher_is_better else a < b

        if previous is not None and not better(rec.value, previous):
            return
        if current is None or better(rec.value, current.value):
            found[rec.key] = rec

    for i, s in enumerate(sets):
        if s.set_type not in WORKING or s.status != "completed":
            continue
        if lift.modality == "load_reps":
            est = e1rm(s.load_kg, s.reps, s.rir, cfg)
            if est and est[1] == "high":
                offer(Record("e1rm", est[0], "high", i))
            if s.load_kg and s.reps:
                offer(Record("load", float(s.load_kg), "high", i))
        elif lift.modality == "distance_time" and s.time_s and s.distance_m:
            offer(Record("time_at_distance", s.time_s, "high", i, s.distance_m), False)
        elif lift.modality == "jump" and s.height_cm:
            offer(Record("jump_height", s.height_cm, "medium", i))
    return list(found.values())


# --- readiness and rest ----------------------------------------------------------------------


def readiness(
    sleep_hours: float | None,
    sleep_quality: int | None,
    fatigue: int | None,
    cfg: ScienceDefaults,
) -> str:
    """good | moderate | poor | unknown. Soreness is informational only (science spec §4)."""
    if sleep_hours is None and sleep_quality is None and fatigue is None:
        return "unknown"
    poor_fatigue = cfg.prog("readiness_poor_fatigue")
    poor_quality = cfg.prog("readiness_poor_sleep_quality")
    if (
        (sleep_hours is not None and sleep_hours < cfg.prog("readiness_poor_sleep_h"))
        or (fatigue is not None and fatigue >= poor_fatigue)
        or (sleep_quality is not None and sleep_quality <= poor_quality)
    ):
        return "poor"
    if (
        (sleep_hours is not None and sleep_hours < cfg.prog("readiness_ok_sleep_h"))
        or (fatigue is not None and fatigue >= poor_fatigue - 1)
        or (sleep_quality is not None and sleep_quality <= poor_quality + 1)
    ):
        return "moderate"
    return "good"


def adjust(target: Target, state: str, cfg: ScienceDefaults) -> Target:
    """Poor readiness trims sets and eases effort; it never cancels the session."""
    if state != "poor":
        return target
    keep = 1 - cfg.prog("readiness_set_cut_pct") / 100
    sets = max(1, round(target.sets * keep)) if target.sets else target.sets
    rir = (
        target.rir_target + cfg.prog("readiness_rir_ease")
        if target.rir_target is not None
        else None
    )
    return Target(
        sets=sets,
        rep_min=target.rep_min,
        rep_max=target.rep_max,
        rir_target=rir,
        duration_s=target.duration_s,
        distance_m=target.distance_m,
        contacts=target.contacts,
    )


def default_rest(pattern: str, *, heavy_barbell: bool, cfg: ScienceDefaults) -> int:
    """Rest when the plan gives none: compounds and heavy lifts, isolation, everything else."""
    if heavy_barbell or pattern in MAIN_PATTERNS:
        return int(cfg.prog("rest_heavy_s"))
    if pattern in ISOLATION_PATTERNS:
        return int(cfg.prog("rest_accessory_s"))
    return int(cfg.prog("rest_moderate_s"))
