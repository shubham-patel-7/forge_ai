"""M4 exit criteria for the alternatives engine: the gold set, the science spec §5 table,
and a property test that hard filters always hold."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from app import seed
from app.domain import alternatives as alt
from app.domain import planner
from app.domain.alternatives import Context
from app.domain.planner import Athlete
from app.science import get_science_defaults

CFG = get_science_defaults()
EXERCISES = seed.exercise_infos()
BY_ID = {e.id: e for e in EXERCISES}
ALL_EQUIPMENT = frozenset(seed.catalogue()["equipment"])
GOLD: dict[str, Any] = yaml.safe_load(
    (Path(__file__).parent / "alternatives_gold.yaml").read_text(encoding="utf-8")
)
LIMITATIONS = ["shoulder", "knee", "low_back", "wrist", "elbow", "hamstring", "achilles", "ankle"]


def _equipment(case: dict[str, Any]) -> frozenset[str]:
    preset = GOLD["presets"][case["eq"]]
    owned = ALL_EQUIPMENT if preset == "all" else frozenset(preset)
    return owned - frozenset(case.get("minus", []))


def _context(case: dict[str, Any]) -> Context:
    return Context(
        athlete=Athlete(
            _equipment(case),
            experience=case.get("lvl", "intermediate"),
            training_age_months=24,
            limitations=frozenset(case.get("lim", [])),
        )
    )


def _top3(case: dict[str, Any]) -> list[str]:
    result = alt.find(BY_ID[case["x"]], EXERCISES, _context(case), CFG)
    return [m.exercise.id for m in result.matches[:3]]


def test_every_case_names_real_exercises() -> None:
    for case in GOLD["cases"]:
        assert case["x"] in BY_ID, case
        assert set(case["ok"]) <= set(BY_ID), case


def test_gold_set_top3_hits_at_least_90_percent() -> None:
    misses = [
        (case["x"], case["eq"], _top3(case))
        for case in GOLD["cases"]
        if not set(case["ok"]) & set(_top3(case))
    ]
    rate = 1 - len(misses) / len(GOLD["cases"])
    assert len(GOLD["cases"]) >= 100
    assert rate >= 0.9, f"{rate:.0%} hit rate; misses: {misses}"


@pytest.mark.parametrize("case", GOLD["cases"], ids=lambda c: f"{c['x']}-{c['eq']}")
def test_gold_case_never_breaks_a_hard_filter(case: dict[str, Any]) -> None:
    ctx = _context(case)
    for match in alt.find(BY_ID[case["x"]], EXERCISES, ctx, CFG).matches:
        assert planner.has_equipment(match.exercise, ctx.athlete.equipment), match.exercise.id
        assert planner.blocked(match.exercise, ctx.athlete, CFG) is None, match.exercise.id


# Science spec §5 "Alternatives: expected fidelity", judged for a full gym, intermediate.
SPEC_TABLE = [
    ("barbell_bench_press", "dumbbell_bench_press", {"close"}),
    ("barbell_bench_press", "machine_chest_press", {"close"}),
    ("barbell_bench_press", "push_up", {"partial"}),
    ("lat_pulldown", "pull_up", {"close"}),
    ("lat_pulldown", "band_assisted_pull_up", {"close"}),
    ("lat_pulldown", "inverted_row", {"partial"}),
    ("leg_press", "split_squat", {"partial"}),
    ("leg_press", "bodyweight_squat", {"loose"}),
    ("seated_dumbbell_press", "pike_push_up", {"partial"}),
    ("cable_pushdown", "band_pushdown", {"close"}),
    ("cable_pushdown", "close_grip_push_up", {"loose", "partial"}),
    ("lying_leg_curl", "slider_leg_curl", {"partial", "close"}),
    ("lying_leg_curl", "nordic_curl", {"partial", "close"}),
]


@pytest.mark.parametrize(("original", "candidate", "expected"), SPEC_TABLE)
def test_science_spec_table(original: str, candidate: str, expected: set[str]) -> None:
    ctx = Context(athlete=Athlete(ALL_EQUIPMENT, experience="intermediate", training_age_months=24))
    match = alt.assess(BY_ID[original], BY_ID[candidate], ctx, CFG)
    assert match.fidelity in expected, f"{match.fidelity} at {match.score:.3f}"


@settings(max_examples=300, deadline=None)
@given(
    original=st.sampled_from(sorted(BY_ID)),
    equipment=st.frozensets(st.sampled_from(sorted(ALL_EQUIPMENT))),
    limitations=st.frozensets(st.sampled_from(LIMITATIONS), max_size=3),
    experience=st.sampled_from(["beginner", "intermediate", "advanced"]),
    months=st.integers(min_value=0, max_value=60),
)
def test_no_result_ever_breaks_a_hard_filter(
    original: str,
    equipment: frozenset[str],
    limitations: frozenset[str],
    experience: str,
    months: int,
) -> None:
    athlete = Athlete(equipment, experience, months, limitations)
    result = alt.find(BY_ID[original], EXERCISES, Context(athlete=athlete), CFG)
    assert (result.status == "ok") == bool(result.matches)
    for match in result.matches:
        assert match.exercise.id != original
        assert planner.has_equipment(match.exercise, equipment)
        assert not match.exercise.contraindications & limitations
        assert planner.blocked(match.exercise, athlete, CFG) is None
        assert match.score < 1
