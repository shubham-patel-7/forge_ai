"""Progression engine (build plan §5.4, science spec §4 and §9). Table-driven, written first."""

from dataclasses import replace
from datetime import date, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain import progression as pg
from app.domain.progression import Context, Lift, LoggedSet, Outing, Target
from app.science import get_science_defaults

CFG = get_science_defaults()
BENCH = Lift("load_reps", "horizontal_push")
SQUAT = Lift("load_reps", "squat")
CURL = Lift("load_reps", "elbow_flexion", uses_dumbbells=True)
HYPER = Target(sets=3, rep_min=6, rep_max=10, rir_target=2)
DAY0 = date(2026, 11, 2)


def _outing(
    reps: list[int],
    load: float | None = 60.0,
    rir: float | None = 2,
    target: Target = HYPER,
    day: int = 0,
    **kw: object,
) -> Outing:
    sets = tuple(LoggedSet(reps=r, load_kg=load, rir=rir) for r in reps)
    return Outing(DAY0 + timedelta(days=day), target, sets, **kw)  # type: ignore[arg-type]


def _rec(lift: Lift, *history: Outing, ctx: Context | None = None) -> pg.Recommendation:
    return pg.recommend(lift, list(history), ctx or Context(), CFG)


# --- the rules that never bend -------------------------------------------------------------


def test_no_history_gives_insufficient_data() -> None:
    rec = _rec(BENCH)
    assert (rec.action, rec.confidence) == ("insufficient_data", "low")


def test_skipped_or_unfinished_sessions_are_not_data() -> None:
    skipped = _outing([10, 10, 10], skipped=True)
    nothing = Outing(DAY0, HYPER, (LoggedSet(reps=10, load_kg=60, status="skipped"),))
    assert _rec(BENCH, skipped, nothing).action == "insufficient_data"


@pytest.mark.parametrize(
    "outing",
    [
        _outing([10, 10, 10], pain=True),
        Outing(DAY0, HYPER, (*_outing([10, 10]).sets, LoggedSet(reps=10, load_kg=60, pain=True))),
    ],
)
def test_pain_blocks_any_increase(outing: Outing) -> None:
    rec = _rec(BENCH, outing)
    assert rec.action == "blocked_pain"
    assert rec.new_load_kg == 60


def test_warm_up_sets_never_count() -> None:
    warmups = tuple(LoggedSet(set_type="warmup", reps=3, load_kg=30) for _ in range(3))
    outing = _outing([10, 10, 10])
    rec = _rec(BENCH, replace(outing, sets=warmups + outing.sets))
    assert rec.action == "increase"


# --- double progression ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lift", "load", "expected"),
    [(BENCH, 60.0, 62.5), (SQUAT, 100.0, 105.0), (CURL, 22.0, 24.0)],
)
def test_top_of_range_on_every_set_increases_by_the_smallest_step(
    lift: Lift, load: float, expected: float
) -> None:
    rec = _rec(lift, _outing([10, 10, 10], load=load))
    assert (rec.action, rec.new_load_kg, rec.new_reps) == ("increase", expected, 6)
    assert rec.method == "double_progression"
    assert dict(rec.evidence)["sets_at_top"] == 3


def test_top_of_range_while_grinding_holds() -> None:
    rec = _rec(BENCH, _outing([10, 10, 10], rir=0))
    assert (rec.action, rec.reason_code) == ("hold", "top_of_range_too_hard")


def test_unlogged_rir_still_progresses_with_less_confidence() -> None:
    rec = _rec(BENCH, _outing([10, 10, 10], rir=None))
    assert (rec.action, rec.confidence) == ("increase", "medium")
    assert _rec(BENCH, _outing([10, 10, 10])).confidence == "high"


def test_within_range_adds_reps() -> None:
    rec = _rec(BENCH, _outing([10, 9, 8]))
    assert (rec.action, rec.new_load_kg, rec.new_reps) == ("add_reps", 60, 9)


def test_missed_sets_hold() -> None:
    rec = _rec(BENCH, _outing([10, 10]))
    assert (rec.action, rec.reason_code) == ("hold", "missed_sets")
    assert pg.explain(rec) == "2 of 3 sets were completed. Repeat the same work at 60 kg."
    bodyweight = _rec(Lift("bodyweight_reps", "squat"), _bw([10]))
    assert pg.explain(bodyweight) == "1 of 3 sets were completed. Repeat the same work."


def test_one_miss_holds_two_misses_at_the_same_load_reduce() -> None:
    once = _rec(BENCH, _outing([8, 6, 5]))
    assert (once.action, once.new_load_kg) == ("hold", 60)
    twice = _rec(BENCH, _outing([8, 6, 5]), _outing([7, 6, 5], day=3))
    assert (twice.action, twice.new_load_kg, twice.reason_code) == ("reduce", 54.0, "missed_twice")


def test_a_step_bigger_than_the_rail_adds_reps_beyond_the_range_instead() -> None:
    rec = _rec(BENCH, _outing([10, 10, 10], load=20))  # 2.5 kg would be a 12.5% jump
    assert (rec.action, rec.new_load_kg, rec.new_reps) == ("add_reps", 20, 12)
    assert rec.reason_code == "step_exceeds_rail"


def test_three_sessions_without_progress_is_a_plateau() -> None:
    history = [_outing([9, 8, 8], day=d) for d in (0, 3, 6)]
    rec = _rec(BENCH, *history)
    assert (rec.action, rec.reason_code) == ("hold", "plateau")


# --- linear and RIR-based ----------------------------------------------------------------------

FIVES = Target(sets=3, rep_min=5, rep_max=5, rir_target=3)
HEAVY = Target(sets=5, rep_min=3, rep_max=5, rir_target=2)


def test_beginner_main_lift_progresses_linearly() -> None:
    rec = _rec(SQUAT, _outing([5, 5, 5], load=60, rir=3, target=FIVES), ctx=Context("beginner"))
    assert (rec.action, rec.new_load_kg, rec.method) == ("increase", 65.0, "linear")


def test_linear_is_only_for_main_lifts_in_the_first_weeks() -> None:
    curl = _rec(CURL, _outing([10, 10, 10], load=10), ctx=Context("beginner"))
    assert curl.method == "double_progression"
    old = _outing([5, 5, 5], load=60, rir=3, target=FIVES)
    late = replace(old, local_date=DAY0 + timedelta(weeks=13))
    assert _rec(SQUAT, old, late, ctx=Context("beginner")).method != "linear"


@pytest.mark.parametrize(
    ("rir", "action", "load"),
    [(4, "increase", 105.0), (2, "hold", 100.0), (0, "reduce", 95.0)],
)
def test_strength_range_progresses_by_reps_in_reserve(rir: float, action: str, load: float) -> None:
    rec = _rec(SQUAT, _outing([5] * 5, load=100, rir=rir, target=HEAVY))
    assert (rec.method, rec.action, rec.new_load_kg) == ("rir_based", action, load)


def test_rir_based_without_rir_falls_back_to_double_progression() -> None:
    rec = _rec(SQUAT, _outing([5] * 5, load=100, rir=None, target=HEAVY))
    assert rec.method == "double_progression"


# --- deloads -------------------------------------------------------------------------------------


def test_falling_performance_with_poor_readiness_flags_a_deload() -> None:
    history = [
        _outing([10, 10, 9], day=0),
        _outing([9, 8, 8], day=3, readiness="poor"),
        _outing([8, 7, 6], day=6, readiness="poor"),
    ]
    rec = _rec(BENCH, *history)
    assert (rec.action, rec.new_load_kg) == ("deload_flag", 60)


def test_falling_performance_alone_is_not_a_deload() -> None:
    history = [_outing([10, 10, 9]), _outing([9, 8, 8], day=3), _outing([8, 7, 6], day=6)]
    assert _rec(BENCH, *history).action != "deload_flag"


def test_planned_deload_keeps_the_load_and_cuts_sets() -> None:
    ctx = Context(next_deload=True, next_target=replace(HYPER, sets=2))
    rec = _rec(BENCH, _outing([10, 10, 10]), ctx=ctx)
    assert (rec.action, rec.new_load_kg, rec.new_sets) == ("change_sets", 60, 2)
    assert rec.reason_code == "planned_deload"


# --- other modalities --------------------------------------------------------------------------


def _bw(reps: list[int], **kw: object) -> Outing:
    sets = tuple(LoggedSet(reps=r, rir=2, **kw) for r in reps)  # type: ignore[arg-type]
    return Outing(DAY0, HYPER, sets)


def test_bodyweight_at_the_top_moves_to_a_harder_variation() -> None:
    rec = _rec(Lift("bodyweight_reps", "horizontal_push"), _bw([10, 10, 10]))
    assert (rec.action, rec.new_load_kg, rec.reason_code) == ("increase", None, "harder_variation")


def test_assisted_at_the_top_takes_away_assistance() -> None:
    rec = _rec(Lift("assisted_reps", "vertical_pull"), _bw([10, 10, 10], assist_kg=30))
    assert (rec.action, rec.reason_code) == ("increase", "less_assistance")
    assert dict(rec.evidence)["new_assist_kg"] == 25


SPRINT = Lift("distance_time", "sprint", quality=True)
SPRINT_T = Target(sets=4, distance_m=30)


def _sprints(times: list[float]) -> Outing:
    return Outing(DAY0, SPRINT_T, tuple(LoggedSet(distance_m=30, time_s=t) for t in times))


def test_sprint_output_drop_cuts_the_reps() -> None:
    rec = _rec(SPRINT, _sprints([4.6, 4.65, 4.9, 5.0]))
    assert (rec.action, rec.new_sets, rec.reason_code) == ("change_sets", 2, "output_drop")
    assert rec.method == "modality_specific"


def test_steady_sprints_hold_and_name_the_best_time() -> None:
    rec = _rec(SPRINT, _sprints([4.6, 4.62, 4.61, 4.63]))
    assert (rec.action, rec.reason_code) == ("hold", "match_best")
    assert dict(rec.evidence)["best_time_s"] == 4.6


JUMP = Lift("jump", "jump", quality=True)


def _jumps(contacts: list[int], heights: list[float | None] | None = None) -> Outing:
    hs = heights or [None] * len(contacts)
    sets = tuple(LoggedSet(contacts=c, height_cm=h) for c, h in zip(contacts, hs, strict=True))
    return Outing(DAY0, Target(sets=len(contacts), contacts=contacts[0]), sets)


def test_jumps_add_contacts_within_the_session_cap() -> None:
    rec = _rec(JUMP, _jumps([5, 5, 5, 5]))
    assert (rec.action, rec.new_reps) == ("add_reps", 6)


def test_jumps_hold_at_the_contact_cap() -> None:
    rec = _rec(JUMP, _jumps([25, 25, 25, 25]), ctx=Context("intermediate"))
    assert (rec.action, rec.reason_code) == ("hold", "contacts_cap")


def test_jump_height_drop_cuts_sets() -> None:
    rec = _rec(JUMP, _jumps([5, 5, 5], [50, 49, 44]))
    assert (rec.action, rec.new_sets) == ("change_sets", 2)


ZONE2 = Lift("cardio_zone", "zone2")


def _zone2(seconds: int) -> Outing:
    return Outing(DAY0, Target(sets=1, duration_s=1800), (LoggedSet(duration_s=seconds),))


def test_zone2_builds_duration_then_holds() -> None:
    assert _rec(ZONE2, _zone2(1800)).new_duration_s == 2100
    capped = _rec(ZONE2, _zone2(2400))
    assert (capped.action, capped.reason_code) == ("hold", "zone2_max_duration")


def test_other_modalities_are_tracked_not_progressed() -> None:
    rec = _rec(Lift("timed", "core"), Outing(DAY0, Target(sets=2), (LoggedSet(duration_s=30),)))
    assert (rec.action, rec.reason_code) == ("hold", "tracked_only")


# --- reasons -----------------------------------------------------------------------------------


def test_every_reason_code_has_readable_text() -> None:
    assert set(pg.REASONS) == set(pg.REASON_CODES)
    rec = _rec(BENCH, _outing([10, 10, 10]))
    text = pg.explain(rec)
    assert "62.5" in text and "{" not in text


# --- e1RM and records (science spec §9 golden cases) --------------------------------------------


def test_epley_golden_values() -> None:
    assert pg.e1rm(100, 5, None, CFG) == (116.7, "high")
    assert pg.e1rm(100, 5, 2, CFG) == (123.3, "high")
    assert pg.e1rm(60, 12, None, CFG) == (84.0, "low")
    assert pg.e1rm(60, 0, None, CFG) is None


def test_records_beat_the_previous_best_and_ignore_warm_ups() -> None:
    sets = [
        LoggedSet(set_type="warmup", reps=5, load_kg=200),
        LoggedSet(reps=5, load_kg=100, rir=2),
        LoggedSet(reps=15, load_kg=90),
    ]
    found = {r.record_type: r for r in pg.records(BENCH, sets, {"e1rm": 120.0}, CFG)}
    assert found["e1rm"].value == 123.3 and found["e1rm"].set_index == 1
    assert found["load"].value == 100
    assert pg.records(BENCH, sets, {"e1rm": 130.0, "load": 100.0}, CFG) == []


def test_sprint_and_jump_records() -> None:
    sprint = pg.records(
        SPRINT, [LoggedSet(distance_m=30, time_s=4.5)], {"time_at_distance:30": 4.6}, CFG
    )
    assert [(r.record_type, r.value) for r in sprint] == [("time_at_distance", 4.5)]
    jump = pg.records(JUMP, [LoggedSet(contacts=5, height_cm=52)], {}, CFG)
    assert [(r.record_type, r.value) for r in jump] == [("jump_height", 52)]


def test_hard_sets() -> None:
    assert pg.is_hard_set(LoggedSet(reps=8, rir=3), CFG)
    assert pg.is_hard_set(LoggedSet(reps=8), CFG)  # unlogged effort counts, labelled in analytics
    assert not pg.is_hard_set(LoggedSet(reps=8, rir=5), CFG)
    assert not pg.is_hard_set(LoggedSet(set_type="warmup", reps=8), CFG)


# --- readiness and rest ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sleep", "quality", "fatigue", "expected"),
    [
        (5.0, None, None, "poor"),
        (8.0, None, 4, "poor"),
        (8.0, 2, 2, "poor"),
        (6.5, None, None, "moderate"),
        (8.0, 4, 2, "good"),
        (None, None, None, "unknown"),
    ],
)
def test_readiness(
    sleep: float | None, quality: int | None, fatigue: int | None, expected: str
) -> None:
    assert pg.readiness(sleep, quality, fatigue, CFG) == expected


def test_poor_readiness_trims_sets_and_eases_effort_but_never_cancels() -> None:
    assert pg.adjust(Target(sets=4, rir_target=2), "poor", CFG) == Target(sets=3, rir_target=3)
    assert pg.adjust(Target(sets=1, rir_target=2), "poor", CFG).sets == 1
    assert pg.adjust(Target(sets=4, distance_m=30), "poor", CFG) == Target(sets=3, distance_m=30)
    assert pg.adjust(Target(sets=4, rir_target=2), "moderate", CFG) == Target(sets=4, rir_target=2)


def test_default_rest() -> None:
    assert pg.default_rest("squat", heavy_barbell=True, cfg=CFG) == 120
    assert pg.default_rest("elbow_flexion", heavy_barbell=False, cfg=CFG) == 60
    assert pg.default_rest("horizontal_push", heavy_barbell=False, cfg=CFG) == 120  # compound
    assert pg.default_rest("core", heavy_barbell=False, cfg=CFG) == 90


# --- properties ----------------------------------------------------------------------------------

_sets = st.lists(
    st.builds(
        LoggedSet,
        set_type=st.sampled_from(["working", "warmup"]),
        status=st.sampled_from(["completed", "completed", "skipped"]),
        reps=st.integers(0, 14),
        load_kg=st.floats(5, 200).map(lambda x: round(x, 1)),
        rir=st.one_of(st.none(), st.integers(0, 5).map(float)),
        pain=st.booleans(),
    ),
    min_size=1,
    max_size=6,
)
_history = st.lists(
    st.builds(
        Outing,
        local_date=st.dates(DAY0, DAY0 + timedelta(days=200)),
        target=st.just(HYPER),
        sets=_sets.map(tuple),
        pain=st.booleans(),
        readiness=st.sampled_from(["good", "poor", "unknown"]),
    ),
    max_size=5,
).map(lambda h: sorted(h, key=lambda o: o.local_date))


@settings(max_examples=300)
@given(_history, st.sampled_from([BENCH, SQUAT, CURL]), st.sampled_from(["beginner", "advanced"]))
def test_never_unsafe_and_always_the_same(history: list[Outing], lift: Lift, level: str) -> None:
    ctx = Context(level)
    rec = pg.recommend(lift, history, ctx, CFG)
    assert rec == pg.recommend(lift, history, ctx, CFG)  # recomputing gives the same answer
    assert rec.reason_code in pg.REASON_CODES
    if rec.action != "increase":
        return
    last = [o for o in history if not o.skipped and pg.working(o)][-1]
    assert not last.pain and not any(s.pain for s in last.sets)
    done = pg.working(last)
    assert len(done) >= (last.target.sets or 0)
    previous = max(s.load_kg or 0 for s in done)
    assert rec.new_load_kg is not None
    assert rec.new_load_kg <= previous * (1 + CFG.rail("max_single_load_jump_pct") / 100) + 1e-9
