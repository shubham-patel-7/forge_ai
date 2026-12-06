"""Science spec §9 rows for M2: slot resolution, planned deload, speed/power prompts, spacing,
plus the §2 safety behaviour the planner must enforce."""

import pytest

from app import seed
from app.domain import generate, planner
from app.domain.planner import Athlete, Day, Week
from app.science import get_science_defaults

CFG = get_science_defaults()
EXERCISES = seed.exercise_infos()
BY_ID = {e.id: e for e in EXERCISES}
FULL_GYM = frozenset(seed.catalogue()["equipment"])
# No track, no box, no medicine ball (build plan M2 exit criterion).
HOME = frozenset({"dumbbell", "bench", "resistance_band"})


def _athlete(equipment: frozenset[str], **over: object) -> Athlete:
    base: dict[str, object] = {"experience": "intermediate", "training_age_months": 24}
    return Athlete(equipment, **(base | over))  # type: ignore[arg-type]


def _block(athlete: Athlete) -> list[Week]:
    return [
        planner.fill_week(w, EXERCISES, athlete, CFG)[0]
        for w in seed.library_weeks("athletic_block")
    ]


def _slots(weeks: list[Week]):  # type: ignore[no-untyped-def]
    return [s for w in weeks for d in w.days for s in d.slots]


@pytest.mark.parametrize("equipment", [FULL_GYM, HOME, frozenset()], ids=["gym", "home", "none"])
def test_reference_block_resolves_to_exercises_the_user_can_do(equipment: frozenset[str]) -> None:
    for slot in _slots(_block(_athlete(equipment))):
        assert slot.exercise_id is not None, slot.intent
        assert planner.has_equipment(BY_ID[slot.exercise_id], equipment), slot.exercise_id


def test_home_fallbacks_say_why() -> None:
    swapped = [s for s in _slots(_block(_athlete(HOME))) if s.fallback]
    assert swapped and all(s.reason and s.reason.startswith("Replaces ") for s in swapped)


@pytest.mark.parametrize("limitation", ["knee", "achilles", "hamstring", "low_back"])
def test_limitations_remove_high_impact_and_contraindicated_work(limitation: str) -> None:
    athlete = _athlete(FULL_GYM, limitations=frozenset({limitation}))
    for slot in _slots(_block(athlete)):
        if slot.exercise_id:
            exercise = BY_ID[slot.exercise_id]
            assert not exercise.high_impact, exercise.id
            assert limitation not in exercise.contraindications, exercise.id


def test_new_trainees_get_no_high_impact_work() -> None:
    athlete = _athlete(FULL_GYM, experience="beginner", training_age_months=2)
    for slot in _slots(_block(athlete)):
        assert not BY_ID[slot.exercise_id or ""].high_impact


def test_speed_and_heavy_work_never_ask_for_rir_or_failure() -> None:
    quality = [s for s in _slots(_block(_athlete(FULL_GYM))) if s.quality]
    assert any(s.category == "strength" for s in quality), "heavy 3-5 sets count"
    for slot in quality:
        assert "rir_target" not in slot.prescription
        assert "Stop when output drops" in str(slot.prescription["notes"])
        if slot.category == "speed_power":
            assert float(slot.prescription["rest_s"]) >= 90


def test_week_four_keeps_intensity_and_cuts_volume() -> None:
    weeks = _block(_athlete(FULL_GYM))
    deloaded = planner.deload(weeks[2], CFG.training_number("deload_volume_multiplier"))
    for before, after in zip(
        [s for d in weeks[2].days for s in d.slots],
        [s for d in deloaded.days for s in d.slots],
        strict=True,
    ):
        same = {k: v for k, v in before.prescription.items() if k not in ("sets", "contacts")}
        assert same == {k: v for k, v in after.prescription.items() if k in same}
        if "sets" in before.prescription:
            sets = float(before.prescription["sets"])
            assert float(after.prescription["sets"]) == max(1, round(sets * 0.7))
    assert seed.library_weeks("athletic_block")[3].deload


def test_play_after_heavy_hinge_and_sprint_is_flagged_optional() -> None:
    week = _block(_athlete(FULL_GYM))[1]
    assert any("Optional and low intensity" in f for f in planner.week_flags(week, CFG)[5])


def test_three_heavy_days_in_a_row_are_flagged() -> None:
    week = Week(1, "x", tuple(Day(i, "d", "heavy") for i in range(3)))
    assert "Too many heavy days" in planner.week_flags(week, CFG)[2][0]


# --- Generation ------------------------------------------------------------------------


def _generate(category: str, days: int, minutes: int, athlete: Athlete) -> generate.Plan:
    spec = seed.programmes()
    cat = spec["categories"][category]
    split = spec["splits"][days]
    base = [
        Day(
            weekday,
            spec["days"][key]["title"],
            "heavy" if i % 2 == 0 else "moderate",
            slots=tuple(
                seed.slot(k, cat["main_scheme"])
                for k in cat.get("prepend", []) + spec["days"][key]["slots"]
            ),
        )
        for i, (key, weekday) in enumerate(zip(split["days"], split["weekdays"], strict=True))
    ]
    return generate.build(
        base_days=seed.with_rest_days(base),
        weeks=4,
        days_per_week=days,
        session_minutes=minutes,
        athlete=athlete,
        exercises=EXERCISES,
        cfg=CFG,
    )


@pytest.mark.parametrize("days", [2, 3, 4, 5, 6])
@pytest.mark.parametrize("minutes", [30, 60])
@pytest.mark.parametrize("experience", ["beginner", "advanced"])
def test_generated_plans_respect_equipment_duration_and_caps(
    days: int, minutes: int, experience: str
) -> None:
    athlete = _athlete(HOME, experience=experience)
    plan = _generate("hypertrophy", days, minutes, athlete)
    assert [w.number for w in plan.weeks] == [1, 2, 3, 4] and plan.weeks[3].deload
    for week in plan.weeks:
        assert len(week.days) == 7
        assert sum(d.intensity != "rest" for d in week.days) == days
        for day in week.days:
            assert planner.estimate_minutes(day, CFG) <= minutes
            for slot in day.slots:
                assert slot.prescription
                if slot.exercise_id:
                    assert planner.has_equipment(BY_ID[slot.exercise_id], HOME)
        totals = planner.weekly_hard_sets(week.days, BY_ID, CFG)
        assert max(totals.values()) <= planner.volume_cap(experience, CFG) <= 25


def test_beginners_are_capped_at_four_days() -> None:
    assert planner.allowed_days(6, "beginner", CFG) == 4
    assert planner.allowed_days(6, "intermediate", CFG) == 5
    assert planner.allowed_days(6, "advanced", CFG) == 6


def test_low_intensity_plans_pass_their_own_check() -> None:
    athlete = _athlete(FULL_GYM, low_intensity_only=True)
    plan = _generate("athletic", 3, 60, athlete)
    assert planner.low_intensity_problems(plan.weeks, BY_ID, CFG) == []
    normal = _generate("athletic", 3, 60, _athlete(FULL_GYM))
    assert "speed or power work" in planner.low_intensity_problems(normal.weeks, BY_ID, CFG)


def test_every_catalogue_entry_is_well_formed() -> None:
    cat = seed.catalogue()
    for slug, spec in cat["exercises"].items():
        assert spec["p"] in cat["patterns"], slug
        assert set(seed.muscle_activations(spec)) <= set(cat["muscles"]), slug
        assert 1 <= len(spec["cues"]) <= 3, slug
        for group in spec.get("eq", []):
            assert set(group.split("|")) <= set(cat["equipment"]), slug
        for key in ("reg", "pro"):
            assert spec.get(key) is None or spec[key] in cat["exercises"], slug
    for name, spec in seed.programmes()["slots"].items():
        assert set(spec["patterns"]) <= set(cat["patterns"]), name
