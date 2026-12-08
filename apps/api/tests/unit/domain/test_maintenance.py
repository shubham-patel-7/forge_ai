"""Adaptive maintenance (science spec §6.1, §7, §9). Written before the engine."""

import random
from datetime import date, timedelta

import pytest

from app.domain import maintenance as mt
from app.domain.maintenance import Day, Inputs
from app.science import get_science_defaults

CFG = get_science_defaults()
TODAY = date(2026, 12, 7)


def _simulate(
    true_tdee: float,
    intake: float,
    days: int = 56,
    *,
    seed: int = 1,
    complete_every: int = 1,
    weigh_every: int = 1,
    start_kg: float = 85.0,
) -> tuple[list[Day], list[tuple[date, float]]]:
    """Intake with day-to-day noise, body mass from the energy balance, scale water noise."""
    rng = random.Random(seed)
    mass = start_kg
    logged: list[Day] = []
    weights: list[tuple[date, float]] = []
    for i in range(days):
        day = TODAY - timedelta(days=days - i)
        eaten = intake + rng.gauss(0, 200)
        if i % weigh_every == 0:
            weights.append((day, round(mass + rng.gauss(0, 0.6), 1)))
        logged.append(Day(day, round(eaten), complete=(i % complete_every == 0)))
        mass -= (true_tdee - eaten) / CFG.nut("kcal_per_kg_body_mass")
    return logged, weights


def _estimate(days: list[Day], weights: list[tuple[date, float]], **kw: object) -> mt.Estimate:
    base: dict[str, object] = {"formula_tdee": 2350.0, "base_maintenance": 2350.0, "today": TODAY}
    return mt.estimate(Inputs(days=days, weigh_ins=weights, **(base | kw)), CFG)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("true_tdee", "intake"),
    [(2600, 2100), (2400, 2700), (3000, 2500), (2200, 2200), (2800, 2450)],
)
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_eight_weeks_of_data_recover_the_true_maintenance(
    true_tdee: float, intake: float, seed: int
) -> None:
    est = _estimate(*_simulate(true_tdee, intake, seed=seed))
    assert est.status in ("proposed", "no_change") and est.blend_weight == 1
    assert est.observed_tdee is not None
    assert abs(est.observed_tdee - true_tdee) <= CFG.nut("maintenance_recovery_tolerance_kcal")


@pytest.mark.parametrize(("true_tdee", "intake"), [(2650, 2100), (2400, 2800)])
def test_a_new_users_first_four_weeks_are_not_biased_by_trend_lag(
    true_tdee: float, intake: float
) -> None:
    """The window starts at the first weigh-in, where a smoothed trend has no history yet.

    A cold trend read about 160 kcal low while losing and high while gaining. Single runs
    still scatter with scale noise, so the check is the average over many simulated users.
    """
    errors = []
    for seed in range(100):
        est = _estimate(*_simulate(true_tdee, intake, days=28, seed=seed))
        assert est.observed_tdee is not None
        errors.append(est.observed_tdee - true_tdee)
    assert abs(sum(errors) / len(errors)) <= 40


def test_a_warmed_up_trend_is_used_once_there_is_history() -> None:
    """Eight weeks: the window's start has 28 days of weigh-ins behind it."""
    days, weights = _simulate(2600, 2100, seed=4)
    est = _estimate(days, weights)
    points = mt.trend(weights, CFG)
    first = min(d for d, _ in weights if d >= est.window_start)
    last = max(d for d, _ in weights if d <= est.window_end)
    by_day = dict(points)
    change = (by_day[last] - by_day[first]) / (last - first).days
    usable = [
        d.intake_kcal or 0 for d in days if est.window_start <= d.local_date <= est.window_end
    ]
    expected = sum(usable) / len(usable) - change * CFG.nut("kcal_per_kg_body_mass")
    assert est.observed_tdee == pytest.approx(expected, abs=0.1)


def test_short_window_is_insufficient() -> None:
    est = _estimate(*_simulate(2600, 2100, days=10))
    assert est.status == "insufficient_data" and est.reason == "window_too_short"


def test_a_goal_set_today_never_inverts_the_window() -> None:
    est = _estimate([], [], last_change=TODAY)
    assert est.reason == "window_too_short" and est.window_start <= est.window_end


def test_too_few_complete_days_is_insufficient() -> None:
    est = _estimate(*_simulate(2600, 2100, complete_every=2))
    assert est.status == "insufficient_data" and est.reason == "too_few_complete_days"
    assert est.complete_share is not None and est.complete_share < 0.8


def test_too_few_weigh_ins_is_insufficient() -> None:
    est = _estimate(*_simulate(2600, 2100, weigh_every=3))
    assert est.status == "insufficient_data" and est.reason == "too_few_weigh_ins"


def test_days_after_a_target_change_are_skipped() -> None:
    days, weights = _simulate(2600, 2100)
    est = _estimate(days, weights, last_change=TODAY - timedelta(days=10))
    assert est.status == "insufficient_data" and est.reason == "window_too_short"
    later = _estimate(days, weights, last_change=TODAY - timedelta(days=30))
    assert later.window_start == TODAY - timedelta(days=30) + timedelta(days=7)


def test_travel_and_implausible_days_do_not_count() -> None:
    days, weights = _simulate(2600, 2100)
    days[-3] = Day(days[-3].local_date, 300, complete=True)  # under-logged
    days[-2] = Day(days[-2].local_date, 4000, complete=True, excluded=True)  # travel
    est = _estimate(days, weights)
    assert est.excluded_days == 1 and est.status != "insufficient_data"
    assert abs((est.observed_tdee or 0) - 2600) <= 150


def test_a_single_change_is_capped() -> None:
    est = _estimate(*_simulate(3600, 3600), base_maintenance=2350.0)
    assert est.status == "proposed" and est.proposed_change_pct == CFG.nut(
        "maintenance_max_change_pct"
    )


def test_small_differences_are_not_proposed() -> None:
    est = _estimate(*_simulate(2350, 2100), base_maintenance=2350.0)
    assert est.status == "no_change"


def test_two_weeks_blend_half_with_the_formula() -> None:
    days, weights = _simulate(2600, 2100)
    est = _estimate(days, weights, last_change=TODAY - timedelta(days=21))
    assert est.blend_weight == pytest.approx(0.5)
    assert est.blended_tdee == pytest.approx(0.5 * (est.observed_tdee or 0) + 0.5 * 2350)


def test_fast_loss_is_flagged() -> None:
    est = _estimate(*_simulate(3400, 1500))
    assert "fast_loss" in est.flags


def test_recomputing_gives_the_same_answer() -> None:
    data = _simulate(2600, 2100, seed=9)
    assert _estimate(*data) == _estimate(*data)


def test_trend_smooths_single_weigh_ins() -> None:
    points = [(TODAY + timedelta(days=i), w) for i, w in enumerate([80, 80, 82, 80, 80])]
    smoothed = dict(mt.trend(points, CFG))
    assert smoothed[TODAY + timedelta(days=2)] < 80.5  # a 2 kg spike moves the trend little
    gap = mt.trend([(TODAY, 80.0), (TODAY + timedelta(days=10), 78.0)], CFG)
    assert 78 < gap[-1][1] < 79.5  # a long gap moves it further than one day would
