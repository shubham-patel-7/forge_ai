"""Cross-domain insight rules (build plan M8, drafted PRD §16). Written before the engine."""

import random
from datetime import date, timedelta

import pytest

from app.domain import insights as ins
from app.domain.insights import Facts
from app.science import get_science_defaults

CFG = get_science_defaults()
TODAY = date(2026, 12, 7)


def _series(start: float, end: float, n: int = 6) -> list[tuple[date, float]]:
    return [
        (TODAY - timedelta(days=4 * (n - i)), start + (end - start) * i / (n - 1)) for i in range(n)
    ]


def _codes(facts: Facts) -> list[str]:
    return [i.reason_code for i in ins.evaluate(facts, CFG)]


def test_nothing_to_say_without_data() -> None:
    assert ins.evaluate(Facts(today=TODAY), CFG) == []


def test_fast_loss_alone_is_a_review_that_proposes_a_slower_rate() -> None:
    found = ins.evaluate(Facts(today=TODAY, fast_loss=True, goal_type="fat_loss"), CFG)
    assert [(i.reason_code, i.severity, i.proposes) for i in found] == [
        ("fast_loss", "review", "slower_loss")
    ]


def test_fast_loss_with_falling_strength_is_a_safety_flag() -> None:
    lifts = {"Back squat": _series(140, 128), "Bench press": _series(100, 92)}
    found = ins.evaluate(Facts(today=TODAY, fast_loss=True, goal_type="fat_loss", e1rm=lifts), CFG)
    assert [(i.reason_code, i.severity) for i in found] == [
        ("fast_loss_and_strength_drop", "safety")
    ]
    assert "Back squat" in found[0].body and "Bench press" in found[0].body


def test_one_falling_lift_is_not_enough() -> None:
    lifts = {"Back squat": _series(140, 128), "Bench press": _series(100, 101)}
    assert _codes(Facts(today=TODAY, fast_loss=True, goal_type="fat_loss", e1rm=lifts)) == [
        "fast_loss"
    ]


def test_too_few_points_never_count_as_a_drop() -> None:
    lifts = {"Back squat": _series(140, 120, n=3), "Bench press": _series(100, 85, n=3)}
    assert _codes(Facts(today=TODAY, fast_loss=True, goal_type="fat_loss", e1rm=lifts)) == [
        "fast_loss"
    ]


def test_old_points_are_outside_the_window() -> None:
    old = [(TODAY - timedelta(days=200 + i), 150.0) for i in range(4)]
    lifts = {"Back squat": old + _series(140, 140), "Bench press": old + _series(100, 100)}
    assert ins.strength_change_pct(lifts["Back squat"], TODAY, CFG) == pytest.approx(0)


def test_slower_loss_is_only_proposed_on_a_fat_loss_goal() -> None:
    found = ins.evaluate(Facts(today=TODAY, fast_loss=True, goal_type="maintenance"), CFG)
    assert found[0].proposes is None


def test_low_protein_on_most_logged_days() -> None:
    days = [(120.0, 160.0)] * 5 + [(165.0, 160.0)] * 2
    found = ins.evaluate(Facts(today=TODAY, protein_days=days), CFG)
    assert [i.reason_code for i in found] == ["protein_low"]
    assert "5 of the last 7" in found[0].body


def test_protein_needs_enough_logged_days() -> None:
    assert _codes(Facts(today=TODAY, protein_days=[(100.0, 160.0)] * 4)) == []


def test_missing_maintenance_data_says_what_is_missing() -> None:
    found = ins.evaluate(Facts(today=TODAY, maintenance_reason="too_few_weigh_ins"), CFG)
    assert found[0].reason_code == "maintenance_needs_data"
    assert "weigh" in found[0].body


def test_a_waiting_maintenance_proposal_is_surfaced() -> None:
    found = ins.evaluate(Facts(today=TODAY, maintenance_proposed=True), CFG)
    assert [(i.reason_code, i.proposes) for i in found] == [
        ("maintenance_proposal", "maintenance_adjust")
    ]


def test_poor_readiness_streak_on_a_heavy_day() -> None:
    facts = Facts(today=TODAY, readiness_recent=["poor", "poor", "poor"], today_intensity="heavy")
    assert _codes(facts) == ["poor_readiness_heavy_day"]
    assert _codes(Facts(today=TODAY, readiness_recent=["poor"] * 3, today_intensity="easy")) == []
    assert (
        _codes(
            Facts(today=TODAY, readiness_recent=["poor", "good", "poor"], today_intensity="heavy")
        )
        == []
    )


def test_missed_sessions_this_week() -> None:
    assert _codes(Facts(today=TODAY, planned_so_far=3, done_so_far=1)) == ["missed_sessions"]
    assert _codes(Facts(today=TODAY, planned_so_far=3, done_so_far=2)) == []


def test_plateaued_lifts_are_named() -> None:
    found = ins.evaluate(Facts(today=TODAY, plateaued=["Deadlift"]), CFG)
    assert found[0].reason_code == "plateau" and "Deadlift" in found[0].body


def test_short_sleep() -> None:
    assert _codes(Facts(today=TODAY, short_sleep=True)) == ["short_sleep"]


def test_order_is_safety_then_review_then_info() -> None:
    lifts = {"Back squat": _series(140, 128), "Bench press": _series(100, 92)}
    facts = Facts(
        today=TODAY,
        fast_loss=True,
        goal_type="fat_loss",
        e1rm=lifts,
        short_sleep=True,
        maintenance_proposed=True,
    )
    assert [i.severity for i in ins.evaluate(facts, CFG)] == ["safety", "review", "info"]


def test_same_facts_give_the_same_insights() -> None:
    rng = random.Random(7)
    for _ in range(200):
        facts = Facts(
            today=TODAY,
            fast_loss=rng.random() < 0.5,
            goal_type=rng.choice(["fat_loss", "maintenance", None]),
            e1rm={"A": _series(100, rng.uniform(80, 110)), "B": _series(80, rng.uniform(60, 90))},
            protein_days=[(rng.uniform(80, 180), 160.0) for _ in range(7)],
            readiness_recent=[rng.choice(["poor", "good"]) for _ in range(3)],
            today_intensity=rng.choice(["heavy", "rest", None]),
            planned_so_far=rng.randint(0, 4),
            done_so_far=rng.randint(0, 4),
            short_sleep=rng.random() < 0.5,
        )
        first = ins.evaluate(facts, CFG)
        assert first == ins.evaluate(facts, CFG)
        assert len({i.reason_code for i in first}) == len(first)  # each rule speaks once
