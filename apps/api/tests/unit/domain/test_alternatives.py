"""Alternatives engine behaviour (build plan §5.3, ADR 0004, science spec §5)."""

from dataclasses import replace

import pytest

from app import seed
from app.domain import alternatives as alt
from app.domain.alternatives import Context, Curated
from app.domain.planner import Athlete
from app.science import get_science_defaults

CFG = get_science_defaults()
EXERCISES = seed.exercise_infos()
BY_ID = {e.id: e for e in EXERCISES}
GYM = frozenset(seed.catalogue()["equipment"])


def _ctx(
    equipment: frozenset[str] = GYM,
    experience: str = "intermediate",
    limitations: frozenset[str] = frozenset(),
) -> Context:
    return Context(athlete=Athlete(equipment, experience, 24, limitations))


def _find(original: str, ctx: Context, **kw: object) -> alt.Result:
    return alt.find(BY_ID[original], EXERCISES, ctx, CFG, **kw)  # type: ignore[arg-type]


def _ids(result: alt.Result) -> list[str]:
    return [m.exercise.id for m in result.matches]


# --- shape -----------------------------------------------------------------------------


def test_returns_three_to_five_labelled_matches_never_the_original() -> None:
    result = _find("barbell_bench_press", _ctx(GYM - {"barbell"}))
    assert result.status == "ok"
    assert 3 <= len(result.matches) <= 5
    assert "barbell_bench_press" not in _ids(result)
    for match in result.matches:
        assert match.fidelity in ("close", "partial", "loose")
        assert 0 <= match.score < 1
        assert match.differences, match.exercise.id
        assert match.explanation
        assert {c.name for c in match.components} == {
            "muscle_similarity",
            "pattern_similarity",
            "objective",
            "resistance_adequacy",
            "difficulty",
            "preference",
        }


def test_limit_is_respected() -> None:
    assert len(_find("goblet_squat", _ctx(), limit=3).matches) == 3


def test_results_are_sorted_and_deterministic() -> None:
    first = _find("lat_pulldown", _ctx(GYM - {"lat_pulldown"}))
    again = _find("lat_pulldown", _ctx(GYM - {"lat_pulldown"}))
    assert first == again
    scores = [m.score for m in first.matches]
    assert scores == sorted(scores, reverse=True)


def test_two_different_exercises_never_score_as_identical() -> None:
    twin = replace(BY_ID["dumbbell_bench_press"], id="twin", name="Twin")
    match = alt.assess(BY_ID["dumbbell_bench_press"], twin, _ctx(), CFG)
    assert match.score <= CFG.alt("max_score").number() < 1


# --- hard filters ----------------------------------------------------------------------


def test_equipment_not_usable_now_is_excluded_and_counted() -> None:
    result = _find("barbell_bench_press", _ctx(frozenset({"bench", "squat_rack"})))
    for match in result.matches:
        assert not match.exercise.equipment or all(
            group & {"bench", "squat_rack"} for group in match.exercise.equipment
        )
    assert result.excluded_count > 0


@pytest.mark.parametrize("limitation", ["shoulder", "wrist", "knee", "low_back", "elbow"])
def test_contraindicated_exercises_never_appear(limitation: str) -> None:
    for original in (
        "barbell_bench_press",
        "barbell_back_squat",
        "barbell_deadlift",
        "cable_pushdown",
    ):
        result = _find(original, _ctx(limitations=frozenset({limitation})))
        for match in result.matches:
            assert limitation not in match.exercise.contraindications, match.exercise.id


def test_beginners_are_not_offered_advanced_exercises() -> None:
    result = _find("lat_pulldown", _ctx(GYM - {"lat_pulldown"}, experience="beginner"))
    assert "pull_up" not in _ids(result)
    assert all(m.exercise.beginner for m in result.matches)


def test_high_impact_work_follows_the_readiness_gate() -> None:
    result = _find("box_jump", _ctx(GYM - {"box"}, limitations=frozenset({"knee"})))
    assert result.matches and not any(m.exercise.high_impact for m in result.matches)


def test_other_kinds_of_exercise_are_not_offered() -> None:
    result = _find("track_sprint", _ctx(GYM - {"track"}))
    assert {m.exercise.modality for m in result.matches} <= {"distance_time", "timed"}


# --- scoring ---------------------------------------------------------------------------


def test_limited_equipment_lowers_resistance_adequacy() -> None:
    ctx = _ctx(GYM - {"barbell"})
    full = alt.assess(BY_ID["barbell_bench_press"], BY_ID["dumbbell_bench_press"], ctx, CFG)
    limited = alt.assess(
        BY_ID["barbell_bench_press"],
        BY_ID["dumbbell_bench_press"],
        replace(ctx, limited=frozenset({"dumbbell"})),
        CFG,
    )
    assert limited.score < full.score
    assert any("limited" in d for d in limited.differences)


def test_preference_moves_favourites_up_and_dislikes_down() -> None:
    base = _ctx(GYM - {"barbell"})
    liked = alt.assess(
        BY_ID["barbell_bench_press"],
        BY_ID["machine_chest_press"],
        replace(base, favourites=frozenset({"machine_chest_press"})),
        CFG,
    )
    disliked = alt.assess(
        BY_ID["barbell_bench_press"],
        BY_ID["machine_chest_press"],
        replace(base, dislikes=frozenset({"machine_chest_press"})),
        CFG,
    )
    assert liked.score > disliked.score


def test_unilateral_swap_says_so() -> None:
    match = alt.assess(BY_ID["leg_press"], BY_ID["split_squat"], _ctx(), CFG)
    assert any("One side at a time" in d for d in match.differences)


def test_bodyweight_swap_for_a_loaded_lift_says_the_load_is_limited() -> None:
    match = alt.assess(BY_ID["barbell_bench_press"], BY_ID["push_up"], _ctx(), CFG)
    assert any("bodyweight" in d for d in match.differences)


# --- curated pairs and honesty -----------------------------------------------------------


def test_reviewed_pair_outranks_computed_scores_and_sets_fidelity() -> None:
    curated = {"incline_push_up": Curated("partial", ("Hands raised: lighter",), reviewed=True)}
    result = _find("barbell_bench_press", _ctx(GYM - {"barbell"}), curated=curated)
    first = result.matches[0]
    assert first.exercise.id == "incline_push_up"
    assert first.expert_reviewed and first.fidelity == "partial"
    assert first.differences == ("Hands raised: lighter",)


def test_unreviewed_pair_only_lends_its_wording() -> None:
    curated = {"push_up": Curated("close", ("Body weight only",), reviewed=False)}
    result = _find("barbell_bench_press", _ctx(frozenset()), curated=curated)
    match = next(m for m in result.matches if m.exercise.id == "push_up")
    assert not match.expert_reviewed
    assert match.fidelity != "close"  # the computed label stands
    assert match.differences == ("Body weight only",)


def test_nothing_comparable_gives_no_comparable_option() -> None:
    # With no equipment, nothing else trains the side shoulders.
    result = _find("dumbbell_lateral_raise", _ctx(frozenset()))
    assert result.status == "no_comparable_option"
    assert result.matches == ()


def test_strength_swaps_must_share_muscles() -> None:
    result = _find("cable_crunch", _ctx(frozenset()))
    for match in result.matches:
        overlap = next(c.score for c in match.components if c.name == "muscle_similarity")
        assert overlap >= CFG.alt("min_muscle_similarity").number()


def test_impact_free_sprint_fallback_is_loose_and_honest() -> None:
    result = _find("track_sprint", _ctx(frozenset(), limitations=frozenset({"knee"})))
    assert [m.exercise.id for m in result.matches] == ["seated_arm_drive"]
    assert result.matches[0].fidelity == "loose"
    assert any("Less work for" in d for d in result.matches[0].differences)


def test_closest_regression_must_itself_be_usable() -> None:
    result = alt.find(
        BY_ID["pull_up"],
        [BY_ID["pull_up"]],
        _ctx(frozenset({"resistance_band"})),
        CFG,
        regressions=(BY_ID["band_assisted_pull_up"], BY_ID["band_pulldown"]),
    )
    assert result.status == "no_comparable_option"
    assert result.regression is not None and result.regression.id == "band_pulldown"
