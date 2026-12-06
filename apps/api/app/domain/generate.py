"""Turns a split of slot templates into a block of weeks (science spec §4.1, §4.2)."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.domain import planner
from app.domain.planner import Athlete, Day, ExerciseInfo, Week
from app.domain.science_config import ScienceDefaults


@dataclass(frozen=True)
class Plan:
    weeks: tuple[Week, ...]
    days_per_week: int
    adjustments: tuple[str, ...]


def build(
    *,
    base_days: Sequence[Day],
    weeks: int,
    days_per_week: int,
    session_minutes: int,
    athlete: Athlete,
    exercises: Sequence[ExerciseInfo],
    cfg: ScienceDefaults,
) -> Plan:
    """Fill one week, fit it to the session length, then repeat it with a planned deload."""
    template = Week(1, "Build", tuple(base_days), band="moderate")
    filled, notes = planner.fill_week(template, exercises, athlete, cfg)
    fitted: list[Day] = []
    for day in filled.days:
        if day.slots:
            day, trimmed = planner.fit_to_duration(day, session_minutes, cfg)
            notes += trimmed
        fitted.append(day)
    filled = replace(filled, days=tuple(fitted))

    block = [replace(filled, number=n) for n in range(1, weeks + 1)]
    if weeks >= cfg.training_number("deload_min_block_weeks"):
        light = planner.deload(block[-1], cfg.training_number("deload_volume_multiplier"))
        block[-1] = replace(light, phase="Deload", focus="Same effort, less volume")
    if athlete.low_intensity_only:
        notes.append("Low intensity only until a doctor has cleared you.")
    if any(s.exercise_id is None for d in filled.days for s in d.slots):
        notes.append("Some slots have no suitable exercise yet. Check your equipment list.")
    return Plan(tuple(block), days_per_week, tuple(notes))
