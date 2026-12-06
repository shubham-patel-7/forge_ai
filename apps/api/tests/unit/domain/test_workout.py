"""Rules for logged workouts (build plan §5.2, science spec §2.3 and §4.2)."""

from datetime import datetime, timedelta, timezone
from itertools import permutations

import pytest

from app.domain import workout
from app.domain.workout import ExerciseTally, SetFacts

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)  # noqa: UP017


def _set(**over: object) -> SetFacts:
    base: dict[str, object] = {
        "set_type": "working",
        "status": "completed",
        "reps": 5,
        "load_kg": 100.0,
    }
    return SetFacts(**(base | over))  # type: ignore[arg-type]


# --- done is derived (rule 7) ---------------------------------------------------------


@pytest.mark.parametrize(
    ("skipped", "statuses", "done"),
    [
        (False, [], False),  # nothing logged yet
        (False, ["completed", "completed"], True),
        (False, ["completed", "skipped"], True),
        (False, ["completed", "pending"], False),
        (False, ["pending"], False),
        (True, [], True),  # the user skipped the whole exercise
        (True, ["pending"], True),
    ],
)
def test_exercise_done_is_derived_from_its_sets(
    skipped: bool, statuses: list[str], done: bool
) -> None:
    assert workout.exercise_done(skipped, statuses) is done


# --- progress ---------------------------------------------------------------------------


def test_progress_counts_resolved_working_sets_against_the_plan() -> None:
    tallies = [
        ExerciseTally(
            planned_sets=4, skipped=False, working_statuses=["completed", "completed", "pending"]
        ),
        ExerciseTally(planned_sets=2, skipped=True, working_statuses=[]),
    ]
    assert workout.progress_pct(tallies) == pytest.approx(100 * 4 / 6, abs=0.1)


def test_progress_grows_when_more_sets_than_planned_are_added() -> None:
    tally = ExerciseTally(planned_sets=2, skipped=False, working_statuses=["completed"] * 3)
    assert workout.progress_pct([tally]) == 100.0


def test_progress_of_nothing_is_zero() -> None:
    assert workout.progress_pct([]) == 0.0
    assert workout.progress_pct([ExerciseTally(0, False, [])]) == 0.0


# --- volume and working sets: warm-ups never count (science spec §4) ---------------------


def test_warm_ups_pending_and_skipped_sets_never_count() -> None:
    sets = [
        _set(set_type="warmup", load_kg=40, reps=10),
        _set(load_kg=100, reps=5),
        _set(load_kg=100, reps=5, status="skipped"),
        _set(load_kg=100, reps=5, status="pending"),
        _set(set_type="drop", load_kg=80, reps=6),
    ]
    assert workout.working_set_count(sets) == 2
    assert workout.volume_kg(sets) == 100 * 5 + 80 * 6


def test_volume_is_unknown_without_loaded_sets() -> None:
    assert workout.volume_kg([_set(load_kg=None)]) is None
    assert workout.volume_kg([_set(modality="assisted_reps")]) is None
    assert workout.volume_kg([]) is None


# --- validating a set -------------------------------------------------------------------


def _problem(
    modality: str = "load_reps", quality: bool = False, rir_floor: float = 0, **over: object
) -> str | None:
    return workout.validate_set(_set(**over), modality, quality=quality, rir_floor=rir_floor)


def test_a_normal_set_is_fine() -> None:
    assert _problem(rir=2) is None


def test_quality_work_has_no_rir_and_no_failure() -> None:
    assert "reserve" in (_problem(quality=True, rir=1) or "").lower()
    assert "failure" in (_problem(quality=True, set_type="failure") or "").lower()
    assert _problem(quality=True) is None


def test_heavy_barbell_lifts_keep_a_rep_in_reserve() -> None:
    assert _problem(rir_floor=1, rir=0) is not None
    assert _problem(rir_floor=1, set_type="failure") is not None
    assert _problem(rir_floor=1, rir=1) is None
    assert (
        _problem(rir_floor=1, set_type="warmup", rir=0) is None
    )  # warm-ups are not worked to a limit


def test_metrics_must_match_the_exercise() -> None:
    assert _problem("jump", reps=None, load_kg=None, metrics_modality="distance_time") is not None
    assert _problem("jump", reps=None, load_kg=None, metrics_modality="jump") is None
    assert _problem("jump", reps=None, load_kg=None) is not None  # contacts are required


@pytest.mark.parametrize(
    ("modality", "fields"),
    [
        ("load_reps", {"reps": None}),
        ("bodyweight_reps", {"reps": None}),
        ("timed", {"duration_s": None}),
        ("cardio_zone", {"duration_s": None}),
        ("free_activity", {"duration_s": None}),
        ("distance_time", {"distance_m": None}),
    ],
)
def test_a_completed_set_must_say_what_was_done(modality: str, fields: dict[str, object]) -> None:
    base = {"reps": 5, "duration_s": 30, "distance_m": 20.0, "load_kg": None}
    assert (
        workout.validate_set(_set(**(base | fields)), modality, quality=False, rir_floor=0)
        is not None
    )


def test_pending_and_skipped_sets_need_no_numbers() -> None:
    for status in ("pending", "skipped"):
        assert _problem(status=status, reps=None, load_kg=None) is None


# --- last writer wins, in any delivery order --------------------------------------------


def test_the_newer_write_wins_and_a_tie_goes_to_the_later_arrival() -> None:
    assert workout.incoming_wins(T0 + timedelta(seconds=1), T0)
    assert not workout.incoming_wins(T0, T0 + timedelta(seconds=1))
    assert workout.incoming_wins(T0, T0)


def test_every_delivery_order_converges_to_the_newest_write() -> None:
    """Out-of-order delivery (exit criterion): three edits and a delete, all 24 orders."""
    writes = [
        (T0 + timedelta(seconds=1), {"reps": 5}),
        (T0 + timedelta(seconds=2), {"reps": 6}),
        (T0 + timedelta(seconds=3), {"reps": 7}),
        (T0 + timedelta(seconds=4), None),  # deleted last
    ]
    finals = set()
    for order in permutations(writes):
        state: workout.SetState | None = None
        for ts, payload in order:
            state = workout.merge(state, ts, payload)
        assert state is not None
        finals.add((state.client_updated_at, str(state.payload)))
    assert finals == {(T0 + timedelta(seconds=4), "None")}


def test_a_late_older_edit_cannot_undo_a_delete() -> None:
    state = workout.merge(None, T0 + timedelta(seconds=5), None)
    after = workout.merge(state, T0 + timedelta(seconds=2), {"reps": 9})
    assert after == state


def test_a_newer_edit_after_a_delete_brings_the_set_back() -> None:
    state = workout.merge(None, T0 + timedelta(seconds=5), None)
    assert workout.merge(state, T0 + timedelta(seconds=6), {"reps": 9}).payload == {"reps": 9}
