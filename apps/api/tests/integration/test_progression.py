"""M5 wiring: recommendations and records after a workout, analytics, readiness (rule 4 too)."""

import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import Account
from tests.integration.test_workouts import (
    _complete,
    _first_day,
    _get,
    _send,
    _set,
    _start,
    _upsert,
    lifter,  # noqa: F401  (fixture)
    plan,  # noqa: F401  (fixture)
)

V1 = "/api/v1"
TZ = "Asia/Kolkata"


def _today() -> str:
    return datetime.now(ZoneInfo(TZ)).date().isoformat()


def _rep_exercise(started: dict[str, Any]) -> dict[str, Any]:
    """The first loaded exercise with a rep range above 6 (double progression)."""
    return next(
        e
        for e in started["exercises"]
        if e["performed_exercise"]["logging_modality"] == "load_reps"
        and (e["prescription_snapshot"].get("rep_max") or 0) > 6
    )


def _train_to_top_of_range(
    client: TestClient, account: Account, program: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    started = _start(client, account, program, local_date=_today())
    ex = _rep_exercise(started)
    p = ex["prescription_snapshot"]
    rir = p.get("rir_target")
    warm_up = _set(ex["id"], 0, set_type="warmup", reps=10, load_kg=30)
    work = [_set(ex["id"], i + 1, reps=p["rep_max"], load_kg=60, rir=rir) for i in range(p["sets"])]
    _send(client, account, *[_upsert(s) for s in [warm_up, *work]])
    _complete(client, account, started["id"])
    return started, ex


def _recs(client: TestClient, account: Account, *ids: str) -> list[dict[str, Any]]:
    response = client.get(
        f"{V1}/progression/recommendations", headers=account.headers, params={"exercise_id": ids}
    )
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()
    return found


def test_finishing_a_workout_stores_a_recommendation_with_reason_and_records(
    client: TestClient,
    lifter: Account,  # noqa: F811
    plan: dict[str, Any],  # noqa: F811
) -> None:
    started, ex = _train_to_top_of_range(client, lifter, plan)
    exercise_id = ex["performed_exercise"]["id"]
    [rec] = _recs(client, lifter, exercise_id)
    assert rec["id"] is not None and rec["action"] == "increase"
    assert rec["method"] == "double_progression" and rec["reason_code"] == "top_of_range"
    assert rec["new_load_kg"] > 60 and rec["evidence"] and rec["reason"]

    records = client.get(
        f"{V1}/progression/records",
        headers=lifter.headers,
        params={"workout_session_id": started["id"]},
    ).json()
    kinds = {r["record_type"] for r in records}
    assert "load" in kinds and all(r["workout_session_id"] == started["id"] for r in records)
    assert all(r["value"]["value"] != 30 for r in records)  # the warm-up never counts

    # Finishing again changes nothing (rule 5).
    before = client.get(f"{V1}/progression/history", headers=lifter.headers).json()["items"]
    _complete(client, lifter, started["id"])
    after = client.get(f"{V1}/progression/history", headers=lifter.headers).json()["items"]
    assert before == after and len(after) == sum(not e["skipped"] for e in started["exercises"])

    strength = client.get(
        f"{V1}/analytics/strength",
        headers=lifter.headers,
        params={"exercise_id": exercise_id, "weeks": 4},
    ).json()
    plotted = 1 if ex["prescription_snapshot"]["rep_max"] <= 10 else 0  # e1RM above 10 is low
    assert strength["formula_name"] == "epley_rir" and len(strength["points"]) == plotted
    assert ("e1rm" in kinds) == bool(plotted)

    volume = client.get(f"{V1}/analytics/volume", headers=lifter.headers).json()
    hard = [v for v in volume if v["unit"] == "hard_sets"]
    assert hard and all(v["max_auto_suggested"] == 25 for v in hard)
    primary = max(sum(p["value"] for p in v["weekly"]) for v in hard)
    assert primary == ex["prescription_snapshot"]["sets"]  # warm-ups left out

    consistency = client.get(f"{V1}/analytics/consistency", headers=lifter.headers).json()
    assert sum(w["value"] for w in consistency["weeks"]) == 1
    assert consistency["adherence_pct"] is None  # no active plan yet

    # A plan activated today counts from this week only, not the 12 weeks before it.
    client.post(f"{V1}/programs/{plan['id']}/activate", headers=lifter.headers)
    consistency = client.get(f"{V1}/analytics/consistency", headers=lifter.headers).json()
    planned, this_week = consistency["planned_per_week"], consistency["weeks"][-1]["value"]
    assert consistency["adherence_pct"] == round(100 * min(this_week, planned) / planned, 1)


def test_an_exercise_never_logged_has_no_data_yet(
    client: TestClient,
    lifter: Account,  # noqa: F811
) -> None:
    exercise = client.get(f"{V1}/exercises", headers=lifter.headers).json()["items"][0]
    [rec] = _recs(client, lifter, exercise["id"])
    assert rec["id"] is None and rec["action"] == "insufficient_data" and rec["reason"]


def test_history_pages(
    client: TestClient,
    lifter: Account,  # noqa: F811
    plan: dict[str, Any],  # noqa: F811
) -> None:
    _train_to_top_of_range(client, lifter, plan)
    seen: list[str] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"limit": 1} | ({"cursor": cursor} if cursor else {})
        page = client.get(f"{V1}/progression/history", headers=lifter.headers, params=params)
        assert page.status_code == 200, page.text
        seen += [r["id"] for r in page.json()["items"]]
        if not (cursor := page.json()["next_cursor"]):
            break
    everything = client.get(f"{V1}/progression/history", headers=lifter.headers).json()["items"]
    assert seen == [r["id"] for r in everything] and len(seen) > 1
    bad = client.get(f"{V1}/progression/history", headers=lifter.headers, params={"cursor": "x"})
    assert bad.status_code == 422


def test_poor_readiness_trims_todays_sets_and_eases_effort(
    client: TestClient,
    lifter: Account,  # noqa: F811
    plan: dict[str, Any],  # noqa: F811
) -> None:
    today = _today()
    body = {"timezone": TZ, "sleep_hours": 5, "sleep_quality": 2, "fatigue": 4, "soreness": 3}
    saved = client.put(f"{V1}/recovery/logs/{today}", headers=lifter.headers, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["readiness"] == "poor"
    again = client.put(f"{V1}/recovery/logs/{today}", headers=lifter.headers, json=body)
    assert again.json() == saved.json()  # saving twice keeps one row

    client.post(f"{V1}/programs/{plan['id']}/activate", headers=lifter.headers)
    shown = client.get(
        f"{V1}/workouts/today", headers=lifter.headers, params={"local_date": today, "timezone": TZ}
    ).json()
    assert shown["readiness"] == "poor"
    if shown["kind"] == "training":
        assert any("Readiness is low" in f for f in shown["spacing_flags"])

    started = _start(client, lifter, plan, local_date=today)
    planned = _first_day(plan)["slots"]
    # REC-1: poor readiness trims, it never cancels the session or drops an exercise
    assert len(started["exercises"]) == sum(s["resolved_exercise"] is not None for s in planned)
    for got, slot in zip(started["exercises"], planned, strict=False):
        if slot["prescription"].get("sets"):
            assert got["prescription_snapshot"]["sets"] < slot["prescription"]["sets"] or (
                slot["prescription"]["sets"] == 1
            )
        if slot["prescription"].get("rir_target") is not None:
            assert got["prescription_snapshot"]["rir_target"] > slot["prescription"]["rir_target"]

    summary = client.get(f"{V1}/recovery/summary", headers=lifter.headers).json()
    assert summary["avg_sleep_hours_7d"] == 5 and summary["suggestion"]
    logs = client.get(f"{V1}/recovery/logs", headers=lifter.headers).json()["items"]
    assert [entry["local_date"] for entry in logs] == [today]


def test_readiness_is_for_today_only(client: TestClient, lifter: Account) -> None:  # noqa: F811
    old = (datetime.now(ZoneInfo(TZ)).date() - timedelta(days=3)).isoformat()
    body = {"timezone": TZ, "sleep_hours": 8}
    response = client.put(f"{V1}/recovery/logs/{old}", headers=lifter.headers, json=body)
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_date"
    bad = client.put(
        f"{V1}/recovery/logs/{_today()}", headers=lifter.headers, json={"timezone": "Mars/Base"}
    )
    assert bad.status_code == 422


def test_added_exercises_get_a_default_rest(
    client: TestClient,
    lifter: Account,  # noqa: F811
) -> None:
    started = _start(client, lifter)
    extra = client.get(f"{V1}/exercises", headers=lifter.headers, params={"q": "plank"}).json()
    add = {"op": "add_exercise", "client_op_id": str(uuid.uuid4()),
           "client_updated_at": "2026-12-07T09:00:05+00:00", "exercise_session_id": str(uuid.uuid4()),
           "workout_session_id": started["id"], "exercise_id": extra["items"][0]["id"],
           "position": 0}  # fmt: skip
    _send(client, lifter, add)
    [ex] = _get(client, lifter, started["id"])["exercises"]
    assert ex["prescription_snapshot"]["rest_s"] in (60, 90, 120)


@pytest.mark.parametrize(
    "path",
    ["/progression/history", "/recovery/logs"],
)
def test_nobody_else_sees_progression_or_recovery(
    client: TestClient,
    lifter: Account,  # noqa: F811
    plan: dict[str, Any],  # noqa: F811
    other: Account,
    path: str,
) -> None:
    started, ex = _train_to_top_of_range(client, lifter, plan)
    body = {"timezone": TZ, "sleep_hours": 8}
    client.put(f"{V1}/recovery/logs/{_today()}", headers=lifter.headers, json=body)

    assert client.get(f"{V1}{path}", headers=other.headers).json()["items"] == []
    exercise_id = ex["performed_exercise"]["id"]
    [rec] = _recs(client, other, exercise_id)
    assert rec["id"] is None
    assert client.get(f"{V1}/progression/records", headers=other.headers).json() == []
    foreign = client.get(
        f"{V1}/progression/records",
        headers=other.headers,
        params={"workout_session_id": started["id"]},
    )
    assert foreign.status_code == 404
    strength = client.get(
        f"{V1}/analytics/strength", headers=other.headers, params={"exercise_id": exercise_id}
    ).json()
    assert strength["points"] == []
    assert client.get(f"{V1}/analytics/volume", headers=other.headers).json() == []
    summary = client.get(f"{V1}/recovery/summary", headers=other.headers).json()
    assert summary["readiness"] == "unknown" and summary["avg_sleep_hours_7d"] is None
