"""Rules for logged workouts. Pure: no database, files or network.

Derived values (done, progress, volume) are computed from sets and never stored (rule 7).
Warm-up sets never count towards volume or progress (science spec §4).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

WORKING_TYPES = frozenset({"working", "drop", "failure"})
RESOLVED = frozenset({"completed", "skipped"})
# What a completed set must say, by logging modality.
_NEEDS_REPS = frozenset({"load_reps", "bodyweight_reps", "assisted_reps", "throw"})
_NEEDS_DURATION = frozenset({"timed", "mobility", "cardio_zone", "free_activity"})


@dataclass(frozen=True)
class SetFacts:
    set_type: str
    status: str
    reps: int | None = None
    load_kg: float | None = None
    duration_s: int | None = None
    distance_m: float | None = None
    rir: float | None = None
    metrics_modality: str | None = None  # the `modality` tag of the set's metrics, if any
    modality: str = "load_reps"  # the exercise's logging modality (used for volume)
    metrics_time_s: float | None = None


@dataclass(frozen=True)
class ExerciseTally:
    planned_sets: int
    skipped: bool
    working_statuses: Sequence[str]


def exercise_done(skipped: bool, statuses: Sequence[str]) -> bool:
    """Done only when every set is completed or skipped, or the user skipped the exercise."""
    return skipped or (len(statuses) > 0 and all(s in RESOLVED for s in statuses))


def progress_pct(tallies: Sequence[ExerciseTally]) -> float:
    """Resolved working sets over planned ones. Extra sets raise both sides together."""
    total = resolved = 0
    for tally in tallies:
        planned = max(tally.planned_sets, len(tally.working_statuses))
        total += planned
        resolved += (
            planned if tally.skipped else sum(1 for s in tally.working_statuses if s in RESOLVED)
        )
    return round(100 * resolved / total, 1) if total else 0.0


def _counts(item: SetFacts) -> bool:
    return item.set_type in WORKING_TYPES and item.status == "completed"


def working_set_count(sets: Sequence[SetFacts]) -> int:
    return sum(1 for s in sets if _counts(s))


def volume_kg(sets: Sequence[SetFacts]) -> float | None:
    """Load x reps over completed working sets. Assisted sets have no meaningful load."""
    loaded = [
        s
        for s in sets
        if _counts(s) and s.modality == "load_reps" and s.load_kg is not None and s.reps is not None
    ]
    if not loaded:
        return None
    return round(sum(float(s.load_kg or 0) * float(s.reps or 0) for s in loaded), 2)


def validate_set(item: SetFacts, modality: str, *, quality: bool, rir_floor: float) -> str | None:
    """Why a set cannot be accepted, or None. Mirrors science spec §2.3 and §4.2."""
    if item.metrics_modality is not None and item.metrics_modality != modality:
        return "The measurements do not match this exercise."
    if item.set_type in WORKING_TYPES:
        if quality and item.rir is not None:
            return "Speed and power work has no reps-in-reserve target."
        if quality and item.set_type == "failure":
            return "Speed and power work is never taken to failure."
        if rir_floor > 0 and item.set_type == "failure":
            return "Heavy barbell lifts are not taken to failure."
        if rir_floor > 0 and item.rir is not None and item.rir < rir_floor:
            return f"Heavy barbell lifts keep at least {rir_floor:g} rep in reserve."
    if item.status != "completed":
        return None
    if modality in _NEEDS_REPS and item.reps is None:
        return "Enter the reps."
    if modality in _NEEDS_DURATION and item.duration_s is None:
        return "Enter the time."
    if modality == "distance_time" and item.distance_m is None and item.metrics_time_s is None:
        return "Enter the distance or the time."
    if modality == "jump" and item.metrics_modality != "jump":
        return "Enter the number of ground contacts."
    return None


# --- last writer wins -------------------------------------------------------------------


@dataclass(frozen=True)
class SetState:
    """What the server holds for one set: a payload, or None once deleted."""

    client_updated_at: datetime
    payload: dict[str, Any] | None


def incoming_wins(incoming: datetime, existing: datetime) -> bool:
    """Newer `client_updated_at` wins; a tie goes to whichever arrived later (ADR 0003)."""
    return incoming >= existing


def merge(state: SetState | None, at: datetime, payload: dict[str, Any] | None) -> SetState:
    """Apply one write. A delete keeps its time, so a late older edit cannot undo it."""
    if state is None or incoming_wins(at, state.client_updated_at):
        return SetState(at, payload)
    return state
