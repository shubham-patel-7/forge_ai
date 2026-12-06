"""Rule-based programme planner (science spec §4). Pure: no database, files or LLM.

Safety rules here are hard filters, applied before any preference:
limitation exclusions, the readiness gate for high-impact work, the low-intensity limit after a
positive health check, the beginner caps and the weekly-set rail.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from app.domain.science_config import ScienceDefaults

# Limitations that withhold high-impact work (science spec §4.2 readiness gate).
HIGH_IMPACT_LIMITS = frozenset(
    {"knee", "ankle", "achilles", "hamstring", "low_back", "high_impact"}
)
_STRENGTH_LIKE = frozenset({"load_reps", "bodyweight_reps", "assisted_reps", "timed"})
_COMPATIBLE = {
    "load_reps": _STRENGTH_LIKE,
    "bodyweight_reps": _STRENGTH_LIKE,
    "assisted_reps": _STRENGTH_LIKE,
    "timed": _STRENGTH_LIKE,
    "distance_time": frozenset({"distance_time", "timed"}),
}
TRAINING_CATEGORIES = frozenset({"strength", "accessory"})


@dataclass(frozen=True)
class ExerciseInfo:
    id: str
    name: str
    pattern: str
    modality: str
    muscles: Mapping[str, float]
    equipment: tuple[frozenset[str], ...] = ()  # AND across groups, OR within one
    high_impact: bool = False
    skill: int = 2
    beginner: bool = True
    contraindications: frozenset[str] = frozenset()
    heavy_barbell: bool = False
    order: int = 0  # lower is preferred
    # False for a user's own exercises: no contraindication data, so never picked automatically.
    auto: bool = True
    unilateral: bool = False
    profile: str = "bodyweight"  # free_weight | machine | cable | band | bodyweight | none
    ceiling: str = "medium"  # how much resistance it can offer: high | medium | low


@dataclass(frozen=True)
class Athlete:
    equipment: frozenset[str]
    experience: str = "beginner"
    training_age_months: int = 0
    limitations: frozenset[str] = frozenset()
    low_intensity_only: bool = False


@dataclass(frozen=True)
class Slot:
    intent: str
    category: str
    patterns: tuple[str, ...]
    modality: str
    scheme: str
    main: bool = False
    low_impact: bool = False
    quality: bool = False
    prescription: Mapping[str, float | str] = field(default_factory=dict)
    exercise_id: str | None = None
    fallback: bool = False
    reason: str | None = None


@dataclass(frozen=True)
class Day:
    day_index: int  # 0 = Monday
    title: str
    intensity: str  # heavy | moderate | easy | play | rest
    optional: bool = False
    slots: tuple[Slot, ...] = ()


@dataclass(frozen=True)
class Week:
    number: int
    phase: str
    days: tuple[Day, ...]
    volume_multiplier: float = 1.0
    band: str | None = None
    focus: str | None = None
    deload: bool = False
    notes: str | None = None


# --- Prescriptions ---------------------------------------------------------------------


def prescribe(slot: Slot, modality: str, athlete: Athlete, cfg: ScienceDefaults) -> Slot:
    """Fill a slot's prescription for the modality of the exercise that will do it."""
    v = cfg.training_numbers(slot.scheme)
    p: dict[str, float | str] = {}
    quality = slot.category == "speed_power"
    if slot.category == "conditioning":
        p = {"duration_s": v[0], "zone": 2}
    elif slot.category == "free_activity":
        p = {"duration_s": v[0]}
    elif slot.category == "mobility":
        p = {"sets": v[0], "duration_s": v[1], "rest_s": v[2]}
    elif slot.category == "speed_power" and len(v) == 4:  # sprint
        p = {"sets": v[0], "effort_pct": v[2], "rest_s": v[3]}
        if modality == "timed":
            p["duration_s"] = cfg.training_number("sprint_timed_seconds")
        else:
            p["distance_m"] = v[1]
    elif slot.category == "speed_power" and len(v) == 3:  # jumps, throws
        p = {"sets": v[0], "rep_min": v[1], "rep_max": v[1], "rest_s": v[2]}
        if modality == "jump":
            p["contacts"] = v[0] * v[1]
    else:
        sets, rep_min, rep_max, rir, rest = v
        # Heavy sets of 5 or fewer close to the limit are quality work: no RIR chase (§4.2).
        quality = slot.category == "speed_power" or (rep_max <= 5 and rir <= 2)
        p = {"sets": sets, "rest_s": rest}
        if modality == "timed":
            p["duration_s"] = cfg.training_number("timed_set_seconds")
        else:
            p |= {"rep_min": rep_min, "rep_max": rep_max}
        if athlete.experience == "beginner":
            rir = max(rir, cfg.training_number("beginner_rir"))
            quality = slot.category == "speed_power"
        if athlete.low_intensity_only:
            rir = max(rir, cfg.training_number("beginner_rir"))
        if not quality:
            p["rir_target"] = max(rir, cfg.rail("min_rir_heavy_barbell_without_spotter"))
    if quality:
        p["notes"] = (
            f"Quality first. Stop when output drops about "
            f"{cfg.training_number('quality_stop_drop_pct'):g}%."
        )
    return replace(slot, quality=quality, prescription=p)


# --- Choosing exercises ----------------------------------------------------------------


def compatible(modality: str) -> frozenset[str]:
    """Logging modalities that can stand in for this one."""
    return _COMPATIBLE.get(modality, frozenset({modality}))


def has_equipment(exercise: ExerciseInfo, owned: frozenset[str]) -> bool:
    return all(group & owned for group in exercise.equipment)


def blocked(exercise: ExerciseInfo, athlete: Athlete, cfg: ScienceDefaults) -> str | None:
    """Why this person must not be given this exercise, or None."""
    if exercise.contraindications & athlete.limitations:
        return "it does not suit your limitations"
    if exercise.high_impact and (
        athlete.low_intensity_only
        or athlete.limitations & HIGH_IMPACT_LIMITS
        or athlete.training_age_months < cfg.training_number("readiness_min_training_months")
    ):
        return "high-impact work is not suitable for you yet"
    if athlete.experience == "beginner" and (
        not exercise.beginner or exercise.skill > cfg.training_number("beginner_max_skill")
    ):
        return "it needs more training experience"
    return None


def choose(
    slot: Slot,
    exercises: Sequence[ExerciseInfo],
    athlete: Athlete,
    cfg: ScienceDefaults,
    used: set[str],
) -> tuple[ExerciseInfo | None, str | None]:
    """The exercise for a slot, and why it is not the first choice when it is not."""
    allowed = compatible(slot.modality)
    candidates = sorted(
        (e for e in exercises if e.auto and e.pattern in slot.patterns and e.modality in allowed),
        key=lambda e: (slot.patterns.index(e.pattern), e.order),
    )
    if slot.low_impact:
        candidates = [e for e in candidates if not e.high_impact]
    usable = [
        e
        for e in candidates
        if has_equipment(e, athlete.equipment) and blocked(e, athlete, cfg) is None
    ]
    if not usable:
        return None, "Nothing in the library suits your equipment and limitations."
    # Prefer something not already used this week, keeping pattern preference first.
    chosen = min(usable, key=lambda e: (slot.patterns.index(e.pattern), e.id in used, e.order))
    used.add(chosen.id)
    first = candidates[0]
    why = None
    if first.id != chosen.id:
        why = blocked(first, athlete, cfg)
        if why is None and not has_equipment(first, athlete.equipment):
            why = "you do not have the equipment for it"
    return chosen, f"Replaces {first.name}: {why}." if why else None


def resolve(
    slot: Slot,
    exercises: Sequence[ExerciseInfo],
    athlete: Athlete,
    cfg: ScienceDefaults,
    used: set[str],
) -> Slot:
    """`choose`, then prescribe for the chosen exercise's modality."""
    chosen, reason = choose(slot, exercises, athlete, cfg, used)
    return replace(
        prescribe(slot, chosen.modality if chosen else slot.modality, athlete, cfg),
        exercise_id=chosen.id if chosen else None,
        fallback=chosen is not None and reason is not None,
        reason=reason,
    )


# --- Duration and volume ---------------------------------------------------------------


def estimate_minutes(day: Day, cfg: ScienceDefaults) -> int:
    """Sets x (work + rest) + a transition per exercise (§4 "Session length")."""
    if not day.slots:
        return 0
    seconds = 0.0
    for slot in day.slots:
        p = slot.prescription
        sets = float(p.get("sets", 1))
        work = float(p.get("duration_s", cfg.training_number("work_seconds_per_set")))
        seconds += sets * (work + float(p.get("rest_s", 0)))
        seconds += cfg.training_number("transition_seconds_per_exercise")
    if any(s.category in ("speed_power", "strength") for s in day.slots):
        seconds += cfg.training_number("warmup_seconds")
    return round(seconds / 60)


def _with_sets(slot: Slot, sets: float) -> Slot:
    p = dict(slot.prescription) | {"sets": sets}
    if "contacts" in p:
        p["contacts"] = sets * float(p["rep_max"])
    return replace(slot, prescription=p)


def fit_to_duration(day: Day, minutes: int, cfg: ScienceDefaults) -> tuple[Day, list[str]]:
    """Shorten a day to the preferred length: accessories first (§4 "Session length")."""
    removed: list[str] = []
    slots = list(day.slots)

    def over() -> bool:
        return estimate_minutes(replace(day, slots=tuple(slots)), cfg) > minutes

    while over() and len(slots) > 1:
        accessories = [i for i, s in enumerate(slots) if s.category == "accessory"]
        if not accessories:
            break
        removed.append(slots.pop(accessories[-1]).intent)
    while over():
        reducible = [i for i, s in enumerate(slots) if float(s.prescription.get("sets", 0)) > 2]
        if not reducible:
            break
        i = reducible[-1]
        slots[i] = _with_sets(slots[i], float(slots[i].prescription["sets"]) - 1)
    while over() and len(slots) > 1:
        removed.append(slots.pop().intent)
    if over() and "sets" not in slots[0].prescription:
        p = dict(slots[0].prescription) | {"duration_s": max(600, (minutes - 2) * 60)}
        slots[0] = replace(slots[0], prescription=p)
    notes = (
        [f"{day.title}: left out {', '.join(removed)} to fit {minutes} minutes."] if removed else []
    )
    return replace(day, slots=tuple(slots)), notes


def weekly_hard_sets(
    days: Iterable[Day], by_id: Mapping[str, ExerciseInfo], cfg: ScienceDefaults
) -> dict[str, float]:
    """Direct sets count 1, indirect 0.5. Speed, power and cardio are not hard sets."""
    credit = cfg.training_number("secondary_set_credit")
    totals: dict[str, float] = {}
    for day in days:
        for slot in day.slots:
            if (
                slot.category not in TRAINING_CATEGORIES
                or slot.exercise_id is None
                or slot.exercise_id not in by_id
            ):
                continue
            for muscle, activation in by_id[slot.exercise_id].muscles.items():
                share = 1.0 if activation >= 1 else credit
                totals[muscle] = totals.get(muscle, 0) + share * float(slot.prescription["sets"])
    return totals


def volume_cap(experience: str, cfg: ScienceDefaults) -> float:
    key = "weekly_sets_cap_beginner" if experience == "beginner" else "weekly_sets_cap_other"
    return min(cfg.training_number(key), cfg.rail("max_weekly_hard_sets_per_muscle"))


def cap_volume(
    days: Sequence[Day], by_id: Mapping[str, ExerciseInfo], experience: str, cfg: ScienceDefaults
) -> tuple[list[Day], bool]:
    """Take one set at a time off the latest accessory until every muscle is under the cap."""
    out = [replace(d, slots=tuple(d.slots)) for d in days]
    cap = volume_cap(experience, cfg)
    trimmed = False
    while True:
        over = {m for m, n in weekly_hard_sets(out, by_id, cfg).items() if n > cap}
        if not over:
            return out, trimmed
        options = [
            (slot.category == "accessory", float(slot.prescription["sets"]), d, i)
            for d, day in enumerate(out)
            for i, slot in enumerate(day.slots)
            if slot.category in TRAINING_CATEGORIES
            and slot.exercise_id is not None
            and slot.exercise_id in by_id
            and over & set(by_id[slot.exercise_id].muscles)
        ]
        if not options:
            return out, trimmed
        _, sets, d, i = max(options)
        slots = list(out[d].slots)
        if sets > 1:
            slots[i] = _with_sets(slots[i], sets - 1)
        else:
            slots.pop(i)
        out[d] = replace(out[d], slots=tuple(slots))
        trimmed = True


def cap_contacts(day: Day, experience: str, cfg: ScienceDefaults) -> Day:
    """Ground-contact limit per session (§4.2)."""
    cap = cfg.training_number(f"contacts_cap_{experience}")
    slots = list(day.slots)
    while sum(float(s.prescription.get("contacts", 0)) for s in slots) > cap:
        i = max(
            (i for i, s in enumerate(slots) if "contacts" in s.prescription),
            key=lambda i: float(slots[i].prescription["contacts"]),
        )
        sets = float(slots[i].prescription["sets"])
        if sets <= 1:
            slots.pop(i)
        else:
            slots[i] = _with_sets(slots[i], sets - 1)
    return replace(day, slots=tuple(slots))


def deload(week: Week, multiplier: float) -> Week:
    """Same intensity, less volume (§4 "Deload")."""
    days = tuple(
        replace(
            day,
            slots=tuple(
                _with_sets(s, max(1.0, round(float(s.prescription["sets"]) * multiplier)))
                if "sets" in s.prescription
                else s
                for s in day.slots
            ),
        )
        for day in week.days
    )
    return replace(week, days=days, volume_multiplier=multiplier, deload=True)


def make_low_intensity(day: Day) -> Day:
    """After a positive health check: no speed or power work, nothing heavy (§2.1)."""
    slots = tuple(
        replace(s, scheme="scheme_light", main=False) if s.main else s
        for s in day.slots
        if s.category != "speed_power"
    )
    intensity = "moderate" if day.intensity == "heavy" else day.intensity
    return replace(day, slots=slots, intensity=intensity)


def low_intensity_problems(
    weeks: Iterable[Week], by_id: Mapping[str, ExerciseInfo], cfg: ScienceDefaults
) -> list[str]:
    """What in a programme breaks the low-intensity limit. Empty means it is allowed."""
    problems: set[str] = set()
    floor = cfg.training_number("beginner_rir")
    for week in weeks:
        for day in week.days:
            if day.intensity == "heavy":
                problems.add("heavy days")
            for slot in day.slots:
                if slot.category == "speed_power":
                    problems.add("speed or power work")
                if (
                    slot.exercise_id
                    and slot.exercise_id in by_id
                    and by_id[slot.exercise_id].high_impact
                ):
                    problems.add("high-impact exercises")
                if slot.category in TRAINING_CATEGORIES and (
                    float(slot.prescription.get("rir_target", 0)) < floor
                ):
                    problems.add("sets taken close to failure")
    return sorted(problems)


# --- Building weeks --------------------------------------------------------------------


def fill_week(
    week: Week,
    exercises: Sequence[ExerciseInfo],
    athlete: Athlete,
    cfg: ScienceDefaults,
) -> tuple[Week, list[str]]:
    """Resolve every slot (pinned exercises are kept), then apply the caps."""
    by_id = {e.id: e for e in exercises}
    used: set[str] = set()
    adjustments: list[str] = []
    days: list[Day] = []
    for day in week.days:
        if athlete.low_intensity_only:
            day = make_low_intensity(day)
        slots = []
        for slot in day.slots:
            pinned = by_id.get(slot.exercise_id or "")
            if pinned:
                used.add(pinned.id)
                slots.append(prescribe(slot, pinned.modality, athlete, cfg))
            else:
                slots.append(resolve(slot, exercises, athlete, cfg, used))
        days.append(cap_contacts(replace(day, slots=tuple(slots)), athlete.experience, cfg))
    days, trimmed = cap_volume(days, by_id, athlete.experience, cfg)
    if trimmed:
        adjustments.append(
            f"Reduced sets so no muscle goes over {volume_cap(athlete.experience, cfg):g} "
            "hard sets a week."
        )
    return replace(week, days=tuple(days)), adjustments


def allowed_days(requested: int, experience: str, cfg: ScienceDefaults) -> int:
    if experience == "beginner":
        return min(requested, int(cfg.training_number("max_days_beginner")))
    if experience == "intermediate":
        return min(requested, int(cfg.training_number("max_days_intermediate")))
    return requested


def week_flags(week: Week, cfg: ScienceDefaults) -> dict[int, list[str]]:
    """Weekly spacing rules (§4.2), keyed by weekday."""
    flags: dict[int, list[str]] = {}
    by_index = {d.day_index: d for d in week.days}
    run = 0
    for index in range(7):
        day = by_index.get(index)
        before = by_index.get(index - 1)
        run = run + 1 if day and day.intensity == "heavy" else 0
        if day is None:
            continue
        if run > cfg.training_number("max_consecutive_high_neural_days"):
            flags.setdefault(index, []).append("Too many heavy days in a row. Make this one easy.")
        if before is None:
            continue
        sprinted = any("sprint" in s.patterns for s in before.slots)
        if (
            day.intensity == "play"
            and before.intensity == "heavy"
            and sprinted
            and any("hinge" in s.patterns for s in before.slots)
        ):
            flags.setdefault(index, []).append(
                "Optional and low intensity: yesterday was a heavy hinge and sprint day."
            )
        elif sprinted and any("sprint" in s.patterns for s in day.slots):
            flags.setdefault(index, []).append("Sprints two days running. Keep these easy.")
        heavy_patterns = {p for s in before.slots if s.category == "strength" for p in s.patterns}
        if day.intensity == before.intensity == "heavy" and any(
            s.category == "strength" and set(s.patterns) & heavy_patterns for s in day.slots
        ):
            flags.setdefault(index, []).append("Same heavy lift pattern within 48 hours.")
    return flags
