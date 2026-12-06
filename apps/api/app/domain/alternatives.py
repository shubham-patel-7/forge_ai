"""Smart alternatives (build plan §5.3, ADR 0004, science spec §5). Pure: no DB, no LLM.

Hard filters first (equipment usable now, the planner's safety blocks, difficulty), then a
weighted score. Every weight and threshold is in `science_defaults.yaml`. Two different
exercises never score as identical, and when nothing is close enough the answer says so.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from app.domain import planner
from app.domain.planner import ExerciseInfo
from app.domain.science_config import ScienceDefaults

LEVELS = ("beginner", "intermediate", "advanced")
_STRENGTH = frozenset({"load_reps", "bodyweight_reps", "assisted_reps"})


# --- describing an exercise -------------------------------------------------------------


def load_profile(
    modality: str, equipment: Sequence[frozenset[str]], categories: Mapping[str, str]
) -> str:
    """How the exercise is loaded, judged from its first (main) equipment group."""
    if modality in ("bodyweight_reps", "assisted_reps"):
        return "bodyweight"
    if modality not in ("load_reps", "timed"):
        return "none"
    if not equipment:
        return "bodyweight"
    group = equipment[0]
    if group == {"resistance_band"}:
        return "band"
    if "cable" in group:
        return "cable"
    kinds = {categories.get(slug) for slug in group}
    for kind in ("free_weight", "machine"):
        if kind in kinds:
            return kind
    return "bodyweight"


def default_ceiling(profile: str) -> str:
    """Bands and bodyweight offer less resistance unless the catalogue says otherwise."""
    return "medium" if profile in ("band", "bodyweight") else "high"


# --- inputs and outputs -----------------------------------------------------------------


@dataclass(frozen=True)
class Context:
    athlete: planner.Athlete  # `equipment` is what can be used right now
    limited: frozenset[str] = frozenset()  # usable, but marked limited
    favourites: frozenset[str] = frozenset()
    dislikes: frozenset[str] = frozenset()
    performed: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Curated:
    """A row of `exercise_equivalencies` for this original."""

    fidelity: str
    differences: tuple[str, ...]
    reviewed: bool


@dataclass(frozen=True)
class Component:
    name: str
    score: float
    weight: float


@dataclass(frozen=True)
class Match:
    exercise: ExerciseInfo
    score: float
    fidelity: str
    components: tuple[Component, ...]
    differences: tuple[str, ...]
    explanation: str
    expert_reviewed: bool = False


@dataclass(frozen=True)
class Result:
    status: str  # ok | no_comparable_option
    matches: tuple[Match, ...] = ()
    regression: ExerciseInfo | None = None
    progression: ExerciseInfo | None = None
    excluded_count: int = 0
    reasons: Mapping[str, int] = field(default_factory=dict)


# --- hard filters -----------------------------------------------------------------------


def _level(ctx: Context) -> int:
    return LEVELS.index(ctx.athlete.experience) if ctx.athlete.experience in LEVELS else 0


def exclusion(candidate: ExerciseInfo, ctx: Context, cfg: ScienceDefaults) -> str | None:
    """Why this exercise cannot be offered to this person now, or None."""
    if not planner.has_equipment(candidate, ctx.athlete.equipment):
        return "equipment"
    if planner.blocked(candidate, ctx.athlete, cfg):
        return "safety"
    top = cfg.alt("level_skill").numbers()[_level(ctx)] + cfg.alt("max_skill_above_level").number()
    if candidate.skill > top:
        return "difficulty"
    return None


# --- scoring ----------------------------------------------------------------------------


def _cosine(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    norm = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return dot / norm if norm else 0.0


def _objectives(e: ExerciseInfo, cfg: ScienceDefaults) -> set[str]:
    key = f"objectives_{e.ceiling}" if e.modality in _STRENGTH else f"objectives_{e.modality}"
    return set(str(cfg.alt(key).value).split())


def _needs_limited(e: ExerciseInfo, ctx: Context) -> bool:
    free = ctx.athlete.equipment - ctx.limited
    return any(not (group & free) for group in e.equipment)


def _adequacy(original: ExerciseInfo, e: ExerciseInfo, ctx: Context, cfg: ScienceDefaults) -> float:
    score = 1.0
    if original.modality in _STRENGTH and e.modality in _STRENGTH:
        level = _level(ctx)
        mine = cfg.alt(f"adequacy_{e.ceiling}").numbers()[level]
        theirs = cfg.alt(f"adequacy_{original.ceiling}").numbers()[level]
        score = min(1.0, mine / theirs)
    if _needs_limited(e, ctx):
        score *= cfg.alt("limited_factor").number()
    return score


def _difficulty(
    original: ExerciseInfo, e: ExerciseInfo, ctx: Context, cfg: ScienceDefaults
) -> float:
    level = cfg.alt("level_skill").numbers()[_level(ctx)]
    over = max(0.0, e.skill - max(level, original.skill))
    return max(0.0, 1 - over * cfg.alt("difficulty_step_penalty").number())


def _preference(e: ExerciseInfo, ctx: Context, cfg: ScienceDefaults) -> float:
    favourite, done, neutral, disliked = cfg.alt("preference_scores").numbers()
    if e.id in ctx.dislikes:
        return disliked
    if e.id in ctx.favourites:
        return favourite
    return done if e.id in ctx.performed else neutral


def components(
    original: ExerciseInfo, e: ExerciseInfo, ctx: Context, cfg: ScienceDefaults
) -> tuple[Component, ...]:
    pattern = cfg.pair("pattern", original.pattern, e.pattern)
    if "none" not in (original.profile, e.profile):  # loading only matters for strength work
        pattern *= cfg.pair("profile", original.profile, e.profile)
    if original.unilateral != e.unilateral:
        pattern *= cfg.alt("laterality_factor").number()
    mine, theirs = _objectives(e, cfg), _objectives(original, cfg)
    parts = {
        "muscle_similarity": _cosine(original.muscles, e.muscles),
        "pattern_similarity": pattern,
        "objective": len(mine & theirs) / len(mine | theirs),
        "resistance_adequacy": _adequacy(original, e, ctx, cfg),
        "difficulty": _difficulty(original, e, ctx, cfg),
        "preference": _preference(e, ctx, cfg),
    }
    weights = {
        "muscle_similarity": "weight_muscle",
        "pattern_similarity": "weight_pattern",
        "objective": "weight_objective",
        "resistance_adequacy": "weight_resistance",
        "difficulty": "weight_difficulty",
        "preference": "weight_preference",
    }
    return tuple(
        Component(name, round(score, 4), cfg.alt(weights[name]).number())
        for name, score in parts.items()
    )


def fidelity(score: float, cfg: ScienceDefaults) -> str | None:
    if score >= cfg.alt("fidelity_close").number():
        return "close"
    if score >= cfg.alt("fidelity_partial").number():
        return "partial"
    if score >= cfg.alt("min_score").number():
        return "loose"
    return None


# --- words ------------------------------------------------------------------------------


def _words(slug: str) -> str:
    return slug.replace("_", " ")


def differences(
    original: ExerciseInfo, e: ExerciseInfo, parts: Mapping[str, float], ctx: Context
) -> tuple[str, ...]:
    """Template wording of what changes. Never empty: a swap is never identical."""
    out: list[str] = []
    if original.pattern != e.pattern:
        out.append(f"A {_words(e.pattern)} movement instead of a {_words(original.pattern)}")
    if e.unilateral and not original.unilateral:
        out.append("One side at a time: more balance demand, less total load")
    elif original.unilateral and not e.unilateral:
        out.append("Both sides together: no single-side balance work")
    if e.profile != original.profile:
        out.append(
            {
                "machine": "Fixed path: less stabilising work",
                "cable": "Cable: steady tension through the whole range",
                "free_weight": "Free weight: more stabilising work, lower top load",
                "band": "Band: tension rises towards the end of the range",
                "bodyweight": "Load limited to your bodyweight: add tempo, pauses or reps",
            }.get(e.profile, "Loaded differently")
        )
    elif parts["resistance_adequacy"] < 1 and not _needs_limited(e, ctx):
        out.append("Less resistance available: slow the tempo, pause, or add reps")
    lost = sorted(m for m, a in original.muscles.items() if a >= 1 and e.muscles.get(m, 0) < 1)
    gained = sorted(m for m, a in e.muscles.items() if a >= 1 and original.muscles.get(m, 0) < 1)
    if lost:
        out.append(f"Less work for the {', '.join(map(_words, lost))}")
    if gained:
        out.append(f"More work for the {', '.join(map(_words, gained))}")
    if e.skill > original.skill:
        out.append("Needs more skill: start lighter than usual")
    if _needs_limited(e, ctx):
        out.append("Uses equipment you marked as limited")
    return tuple(out) or ("Similar, but a different exercise: expect different numbers",)


def explanation(original: ExerciseInfo, label: str, parts: Mapping[str, float]) -> str:
    reasons = []
    if parts["muscle_similarity"] >= 0.9:
        reasons.append("works the same main muscles")
    elif parts["muscle_similarity"] >= 0.6:
        reasons.append("works most of the same muscles")
    if parts["pattern_similarity"] >= 0.8:
        reasons.append("same kind of movement")
    elif parts["pattern_similarity"] >= 0.5:
        reasons.append("a related movement")
    if parts["resistance_adequacy"] >= 0.9:
        reasons.append("can be loaded enough for you")
    if parts["preference"] >= 1:
        reasons.append("one of your favourites")
    why = ", ".join(reasons) or "the closest option you can do now"
    return f"A {label} match for {original.name}: {why}."


# --- the engine -------------------------------------------------------------------------


def assess(
    original: ExerciseInfo,
    e: ExerciseInfo,
    ctx: Context,
    cfg: ScienceDefaults,
    curated: Curated | None = None,
) -> Match:
    """Score one candidate. Assumes the hard filters have already passed."""
    parts = components(original, e, ctx, cfg)
    by_name = {c.name: c.score for c in parts}
    raw = sum(c.score * c.weight for c in parts) / sum(c.weight for c in parts)
    score = round(min(raw, cfg.alt("max_score").number()), 4)
    label = fidelity(score, cfg) or "loose"
    reviewed = curated is not None and curated.reviewed
    if reviewed and curated:
        label = curated.fidelity
    wording = curated.differences if curated and curated.differences else None
    return Match(
        exercise=e,
        score=score,
        fidelity=label,
        components=parts,
        differences=wording or differences(original, e, by_name, ctx),
        explanation=explanation(original, label, by_name),
        expert_reviewed=reviewed,
    )


def _first_usable(
    options: Sequence[ExerciseInfo], ctx: Context, cfg: ScienceDefaults
) -> ExerciseInfo | None:
    return next((e for e in options if exclusion(e, ctx, cfg) is None), None)


def find(
    original: ExerciseInfo,
    exercises: Sequence[ExerciseInfo],
    ctx: Context,
    cfg: ScienceDefaults,
    *,
    curated: Mapping[str, Curated] | None = None,
    regressions: Sequence[ExerciseInfo] = (),
    progressions: Sequence[ExerciseInfo] = (),
    limit: int = 5,
) -> Result:
    curated = curated or {}
    allowed = planner.compatible(original.modality)
    # Strength swaps must share muscles; speed and cardio swaps are judged by their purpose.
    floor = (
        cfg.alt("min_muscle_similarity").number()
        if original.modality in planner.compatible("load_reps")
        else 0.0
    )
    reasons: dict[str, int] = {}
    matches: list[Match] = []
    for e in exercises:
        if e.id == original.id or not e.auto or e.modality not in allowed:
            continue
        why = exclusion(e, ctx, cfg)
        if why:
            reasons[why] = reasons.get(why, 0) + 1
            continue
        pair = curated.get(e.id)
        match = assess(original, e, ctx, cfg, pair)
        overlap = next(c.score for c in match.components if c.name == "muscle_similarity")
        if match.expert_reviewed or (fidelity(match.score, cfg) and overlap >= floor):
            matches.append(match)
    matches.sort(key=lambda m: (not m.expert_reviewed, -m.score, m.exercise.order, m.exercise.id))
    chosen = tuple(matches[:limit])
    return Result(
        status="ok" if chosen else "no_comparable_option",
        matches=chosen,
        regression=_first_usable(regressions, ctx, cfg),
        progression=_first_usable(progressions, ctx, cfg),
        excluded_count=sum(reasons.values()),
        reasons=reasons,
    )
