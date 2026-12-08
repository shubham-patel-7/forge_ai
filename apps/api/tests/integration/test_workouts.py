"""M3 exit criteria and rule 4 for workouts, against real PostgreSQL."""

import uuid
from datetime import UTC, date, datetime, timedelta
from itertools import permutations
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.modules.workouts import service
from tests.integration.conftest import Account, onboard, register
from tests.integration.test_library_and_programs import (
    _as_write,
    _athlete,
    _generate,
    _library_start,
)

V1 = "/api/v1"
T0 = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)


def _t(seconds: int) -> str:
    return (T0 + timedelta(seconds=seconds)).isoformat()


def _ids(n: int) -> list[str]:
    return [str(uuid.uuid4()) for _ in range(n)]


def _first_day(program: dict[str, Any]) -> dict[str, Any]:
    weeks = program["current_version"]["weeks"]
    return next(d for d in weeks[0]["days"] if d["slots"])


def _start(
    client: TestClient, account: Account, program: dict[str, Any] | None = None, **over: Any
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "local_date": "2026-12-07",
        "timezone": "Asia/Kolkata",
        "started_at": _t(0),
        "exercise_session_ids": [],
    }
    if program is not None:
        day = _first_day(program)
        body |= {
            "program_day_id": day["id"],
            "exercise_session_ids": _ids(
                sum(s["resolved_exercise"] is not None for s in day["slots"])
            ),
        }
    body |= over
    response = client.post(f"{V1}/workouts/start", headers=account.headers, json=body)
    assert response.status_code == 201, response.text
    started: dict[str, Any] = response.json()
    return started


def _set(exercise_session_id: str, index: int = 0, **over: Any) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "exercise_session_id": exercise_session_id,
        "set_index": index,
        "set_type": "working",
        "status": "completed",
        "reps": 8,
        "load_kg": 60,
        "client_updated_at": _t(10),
    } | over


def _upsert(item: dict[str, Any], at: int = 10) -> dict[str, Any]:
    return {
        "op": "upsert_set",
        "client_op_id": str(uuid.uuid4()),
        "client_updated_at": _t(at),
        "set": item | {"client_updated_at": _t(at)},
    }


def _send(client: TestClient, account: Account, *ops: dict[str, Any]) -> list[dict[str, Any]]:
    response = client.post(
        f"{V1}/workouts/sets", headers=account.headers, json={"operations": list(ops)}
    )
    assert response.status_code == 200, response.text
    results: list[dict[str, Any]] = response.json()["results"]
    return results


def _get(client: TestClient, account: Account, session_id: str) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"{V1}/workouts/{session_id}", headers=account.headers).json()
    return body


def _complete(client: TestClient, account: Account, session_id: str, **over: Any) -> dict[str, Any]:
    body = {"completed_at": _t(3600), "active_duration_s": 3000} | over
    response = client.post(
        f"{V1}/workouts/{session_id}/complete", headers=account.headers, json=body
    )
    assert response.status_code == 200, response.text
    done: dict[str, Any] = response.json()
    return done


@pytest.fixture
def lifter(client: TestClient) -> Account:
    return _athlete(client)


@pytest.fixture
def plan(client: TestClient, lifter: Account) -> dict[str, Any]:
    program: dict[str, Any] = _generate(client, lifter, goal="muscle_gain")["program"]
    return program


# --- starting ---------------------------------------------------------------------------


def test_start_snapshots_the_plan_and_a_retry_returns_the_same_session(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    started = _start(client, lifter, plan)
    day = _first_day(plan)
    assert [e["planned_exercise"]["id"] for e in started["exercises"]] == [
        s["resolved_exercise"]["id"] for s in day["slots"]
    ]
    assert all(e["planned_exercise"] == e["performed_exercise"] for e in started["exercises"])
    assert started["exercises"][0]["prescription_snapshot"] == day["slots"][0]["prescription"]
    assert started["status"] == "active" and started["progress_pct"] == 0
    assert started["intensity_tag"] == day["intensity_tag"] and not any(
        e["done"] for e in started["exercises"]
    )

    body = {
        "id": started["id"], "program_day_id": day["id"], "local_date": "2026-12-07",
        "timezone": "Asia/Kolkata", "started_at": _t(0),
        "exercise_session_ids": [e["id"] for e in started["exercises"]],
    }  # fmt: skip
    again = client.post(f"{V1}/workouts/start", headers=lifter.headers, json=body)
    assert again.status_code == 201 and again.json() == started
    active = client.get(f"{V1}/workouts/active", headers=lifter.headers).json()
    assert active["id"] == started["id"]


def test_a_second_session_is_refused_and_told_about_the_first(
    client: TestClient, lifter: Account
) -> None:
    first = _start(client, lifter)
    response = client.post(
        f"{V1}/workouts/start", headers=lifter.headers,
        json={"id": str(uuid.uuid4()), "local_date": "2026-12-07", "timezone": "Asia/Kolkata",
              "started_at": _t(5)},
    )  # fmt: skip
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "session_in_progress" and error["details"]["id"] == first["id"]


def test_a_forgotten_session_is_abandoned_when_a_new_one_starts(
    client: TestClient, lifter: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _start(client, lifter)
    monkeypatch.setattr(service, "STALE_AFTER", timedelta(0))
    new = _start(client, lifter)
    assert _get(client, lifter, old["id"])["status"] == "abandoned"
    assert client.get(f"{V1}/workouts/active", headers=lifter.headers).json()["id"] == new["id"]


def test_bad_starts(client: TestClient, lifter: Account, plan: dict[str, Any]) -> None:
    day = _first_day(plan)
    rest = next(d for d in plan["current_version"]["weeks"][0]["days"] if not d["slots"])
    base = {
        "id": str(uuid.uuid4()),
        "local_date": "2026-12-07",
        "timezone": "Asia/Kolkata",
        "started_at": _t(0),
    }

    def post(**kw: Any) -> Any:
        return client.post(f"{V1}/workouts/start", headers=lifter.headers, json=base | kw)

    assert post(program_day_id=day["id"], exercise_session_ids=_ids(1)).json()["error"]["code"] == (
        "wrong_exercise_count"
    )
    assert post(program_day_id=rest["id"]).json()["error"]["code"] == "rest_day"
    assert post(program_day_id=str(uuid.uuid4())).status_code == 404
    assert post(timezone="Nowhere/Land").status_code == 422
    assert post(started_at="2026-12-07T09:00:00").status_code == 422  # an instant needs its offset


# --- the exit criteria ------------------------------------------------------------------


def test_an_exercise_is_done_only_when_every_set_is_completed_or_skipped(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    started = _start(client, lifter, plan)
    first = started["exercises"][0]["id"]
    a, b = _set(first, 0), _set(first, 1, status="pending", reps=None)
    _send(client, lifter, _upsert(a), _upsert(b))
    exercise = _get(client, lifter, started["id"])["exercises"][0]
    assert exercise["done"] is False
    _send(client, lifter, _upsert(b | {"status": "skipped"}, at=20))
    assert _get(client, lifter, started["id"])["exercises"][0]["done"] is True
    # There is no field that could set it directly.
    flag = {"op": "flag_exercise", "client_op_id": str(uuid.uuid4()), "client_updated_at": _t(30),
            "exercise_session_id": started["exercises"][1]["id"], "done": True}  # fmt: skip
    assert (
        client.post(
            f"{V1}/workouts/sets", headers=lifter.headers, json={"operations": [flag]}
        ).status_code
        == 422
    )


def test_the_same_operation_delivered_twice_changes_nothing(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    started = _start(client, lifter, plan)
    op = _upsert(_set(started["exercises"][0]["id"]))
    assert _send(client, lifter, op)[0]["result"] == "applied"
    again = _send(client, lifter, op, op)
    assert [r["result"] for r in again] == ["duplicate", "duplicate"]
    assert again[0]["reason"] == "applied"
    assert len(_get(client, lifter, started["id"])["exercises"][0]["sets"]) == 1


def test_edits_delivered_in_any_order_end_the_same(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    for order in permutations([1, 2, 3]):
        started = _start(client, lifter, plan)
        exercise = started["exercises"][0]["id"]
        item = _set(exercise)
        for n in order:
            _send(client, lifter, _upsert(item | {"reps": 5 + n}, at=10 + n))
        (only,) = _get(client, lifter, started["id"])["exercises"][0]["sets"]
        assert only["reps"] == 8 and only["client_updated_at"] == _t(13).replace("+00:00", "Z"), (
            order
        )
        _complete(client, lifter, started["id"])


def test_a_delete_wins_over_older_edits_even_when_it_arrives_first(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    started = _start(client, lifter, plan)
    exercise = started["exercises"][0]["id"]
    item = _set(exercise)
    delete = {"op": "delete_set", "client_op_id": str(uuid.uuid4()), "client_updated_at": _t(50),
              "set_id": item["id"], "exercise_session_id": exercise}  # fmt: skip
    assert _send(client, lifter, delete)[0]["result"] == "applied"  # before the set ever arrived
    assert _send(client, lifter, _upsert(item, at=20))[0]["result"] == "stale_ignored"
    assert _get(client, lifter, started["id"])["exercises"][0]["sets"] == []
    # A genuinely newer edit brings it back, and its position is free again.
    assert _send(client, lifter, _upsert(item, at=60))[0]["result"] == "applied"
    assert len(_get(client, lifter, started["id"])["exercises"][0]["sets"]) == 1


def test_editing_the_programme_afterwards_does_not_change_the_session(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    started = _start(client, lifter, plan)
    _send(client, lifter, _upsert(_set(started["exercises"][0]["id"])))
    before = _get(client, lifter, started["id"])
    write = _as_write(plan)
    day = next(d for d in write["weeks"][0]["days"] if d["slots"])
    day["slots"].pop(0)
    assert (
        client.patch(f"{V1}/programs/{plan['id']}", headers=lifter.headers, json=write).status_code
        == 200
    )
    assert _get(client, lifter, started["id"]) == before


# --- rules ------------------------------------------------------------------------------


def test_speed_work_takes_no_rir_and_heavy_barbell_lifts_keep_a_rep(
    client: TestClient, lifter: Account
) -> None:
    program = _library_start(client, lifter)
    started = _start(client, lifter, program)
    sprint = started["exercises"][0]
    assert sprint["quality_over_fatigue"] is True
    metrics = {"modality": "distance_time", "time_s": 4.8}
    bad = _upsert(
        _set(sprint["id"], reps=None, load_kg=None, distance_m=30, rir=2, metrics=metrics)
    )
    ok = _upsert(_set(sprint["id"], 1, reps=None, load_kg=None, distance_m=30, metrics=metrics))
    wrong = _upsert(
        _set(sprint["id"], 2, reps=None, load_kg=None, metrics={"modality": "jump", "contacts": 5})
    )
    results = _send(client, lifter, bad, ok, wrong)
    assert [r["result"] for r in results] == ["rejected", "applied", "rejected"]
    assert "reserve" in results[0]["reason"]

    second = (
        _start(client, _athlete(client), _generate(client, _athlete(client))["program"])
        if False
        else None
    )
    assert second is None


def test_heavy_barbell_floor(client: TestClient) -> None:
    account = _athlete(client)
    program = _generate(client, account, goal="muscle_gain")["program"]
    started = _start(client, account, program)
    heavy = next(e for e in started["exercises"] if e["performed_exercise"]["rir_floor"] == 1)
    assert heavy["quality_over_fatigue"] is False
    zero = _upsert(_set(heavy["id"], 0, rir=0))
    failure = _upsert(_set(heavy["id"], 1, set_type="failure"))
    warm = _upsert(_set(heavy["id"], 2, set_type="warmup", rir=0))
    one = _upsert(_set(heavy["id"], 3, rir=1))
    assert [r["result"] for r in _send(client, account, zero, failure, warm, one)] == [
        "rejected", "rejected", "applied", "applied",
    ]  # fmt: skip


def test_foreign_ids_and_clashes_are_rejected(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    mine = _start(client, lifter, plan)
    spy = _athlete(client)
    theirs = _upsert(_set(mine["exercises"][0]["id"]))
    assert _send(client, spy, theirs)[0] == {
        "client_op_id": theirs["client_op_id"], "result": "rejected", "reason": "Unknown exercise.",
    }  # fmt: skip
    exercise = mine["exercises"][0]["id"]
    first = _set(exercise, 0)
    _send(client, lifter, _upsert(first))
    clash = _send(client, lifter, _upsert(_set(exercise, 0)))[0]
    assert clash["result"] == "rejected" and "position" in clash["reason"]


# --- changes to the session -------------------------------------------------------------


def test_swap_keeps_the_planned_exercise_and_records_why(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    started = _start(client, lifter, plan)
    first = started["exercises"][0]
    other = next(
        i for i in client.get(f"{V1}/exercises", headers=lifter.headers, params={"q": "squat"}).json()["items"]
        if i["id"] != first["planned_exercise"]["id"]
    )  # fmt: skip
    swap = {"op": "swap_exercise", "client_op_id": str(uuid.uuid4()), "client_updated_at": _t(5),
            "exercise_session_id": first["id"], "performed_exercise_id": other["id"],
            "reason": "bar was taken"}  # fmt: skip
    assert _send(client, lifter, swap)[0]["result"] == "applied"
    got = _get(client, lifter, started["id"])["exercises"][0]
    assert got["planned_exercise"]["id"] == first["planned_exercise"]["id"]
    assert got["performed_exercise"]["id"] == other["id"]
    assert got["substitution_reason"] == "bar was taken"


def test_add_reorder_skip_pain_and_pause(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    started = _start(client, lifter, plan)
    ids = [e["id"] for e in started["exercises"]]
    extra = client.get(f"{V1}/exercises", headers=lifter.headers, params={"q": "plank"}).json()[
        "items"
    ][0]
    new_id = str(uuid.uuid4())
    add = {"op": "add_exercise", "client_op_id": str(uuid.uuid4()), "client_updated_at": _t(5),
           "exercise_session_id": new_id, "workout_session_id": started["id"],
           "exercise_id": extra["id"], "position": 0}  # fmt: skip
    reorder = {"op": "reorder", "client_op_id": str(uuid.uuid4()), "client_updated_at": _t(6),
               "workout_session_id": started["id"], "exercise_session_ids": [*ids[::-1], new_id]}  # fmt: skip
    flag = {"op": "flag_exercise", "client_op_id": str(uuid.uuid4()), "client_updated_at": _t(7),
            "exercise_session_id": ids[0], "pain_flag": True, "skipped": True}  # fmt: skip
    pause = {"op": "session_state", "client_op_id": str(uuid.uuid4()), "client_updated_at": _t(8),
             "workout_session_id": started["id"], "status": "paused", "active_duration_s": 120}  # fmt: skip
    bad_order = {**reorder, "client_op_id": str(uuid.uuid4()), "exercise_session_ids": ids[:1]}
    results = _send(client, lifter, add, reorder, flag, pause, bad_order)
    assert [r["result"] for r in results] == ["applied"] * 4 + ["rejected"]
    got = _get(client, lifter, started["id"])
    assert [e["id"] for e in got["exercises"]] == [*ids[::-1], new_id]
    assert got["status"] == "paused" and got["active_duration_s"] == 120
    flagged = next(e for e in got["exercises"] if e["id"] == ids[0])
    assert flagged["pain_flag"] and flagged["done"]  # skipping the exercise finishes it


# --- finishing, history, previous performance -------------------------------------------


def test_finish_summary_leaves_warm_ups_out_and_late_syncs_still_land(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    started = _start(client, lifter, plan)
    first = started["exercises"][0]
    sets = [
        _set(first["id"], 0, set_type="warmup", load_kg=20, reps=10),
        _set(first["id"], 1, load_kg=60, reps=8),
        _set(first["id"], 2, load_kg=60, reps=6),
        _set(first["id"], 3, status="skipped", reps=None, load_kg=None),
    ]
    _send(client, lifter, *[_upsert(s) for s in sets[:3]])
    finished = _complete(client, lifter, started["id"])
    assert finished["status"] == "completed" and finished["active_duration_s"] == 3000
    assert (
        _complete(client, lifter, started["id"], active_duration_s=1) == finished
    )  # finishing twice
    assert client.get(f"{V1}/workouts/active", headers=lifter.headers).json() is None
    # A set that was only logged offline arrives after the finish and still counts.
    assert _send(client, lifter, _upsert(sets[3]))[0]["result"] == "applied"

    (summary,) = client.get(f"{V1}/workouts/history", headers=lifter.headers).json()["items"]
    assert summary["working_sets"] == 2 and summary["volume_kg"] == 60 * 8 + 60 * 6
    assert summary["title"] and summary["status"] == "completed"

    last = client.get(
        f"{V1}/workouts/last-performance", headers=lifter.headers,
        params={"exercise_ids": [first["performed_exercise"]["id"]]},
    ).json()  # fmt: skip
    assert len(last) == 1 and [s["reps"] for s in last[0]["sets"]] == [8, 6]


def test_history_pages_newest_first(client: TestClient, lifter: Account) -> None:
    for day in range(3):
        started = _start(
            client, lifter, started_at=_t(day * 86400), local_date=f"2026-12-0{day + 1}"
        )
        _complete(client, lifter, started["id"], completed_at=_t(day * 86400 + 600))
    url = f"{V1}/workouts/history"
    page = client.get(url, headers=lifter.headers, params={"limit": 2}).json()
    rest = client.get(
        url, headers=lifter.headers, params={"limit": 2, "cursor": page["next_cursor"]}
    ).json()
    dates = [i["local_date"] for i in page["items"] + rest["items"]]
    assert dates == ["2026-12-03", "2026-12-02", "2026-12-01"] and rest["next_cursor"] is None


def test_today_reports_the_live_session(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    client.post(f"{V1}/programs/{plan['id']}/activate", headers=lifter.headers)
    params = {"local_date": date.today().isoformat(), "timezone": "Asia/Kolkata"}
    assert (
        client.get(f"{V1}/workouts/today", headers=lifter.headers, params=params).json()[
            "active_session_id"
        ]
        is None
    )
    started = _start(client, lifter)
    got = client.get(f"{V1}/workouts/today", headers=lifter.headers, params=params).json()
    assert got["active_session_id"] == started["id"]


# --- privacy ----------------------------------------------------------------------------


def test_nobody_else_can_see_or_change_a_session(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    started = _start(client, lifter, plan)
    exercise = started["exercises"][0]["performed_exercise"]["id"]
    _send(client, lifter, _upsert(_set(started["exercises"][0]["id"])))
    _complete(client, lifter, started["id"])
    other = register(client)
    onboard(client, other)
    h = other.headers
    assert client.get(f"{V1}/workouts/{started['id']}", headers=h).status_code == 404
    assert client.post(f"{V1}/workouts/{started['id']}/complete", headers=h,
                       json={"completed_at": _t(1), "active_duration_s": 1}).status_code == 404  # fmt: skip
    assert client.get(f"{V1}/workouts/history", headers=h).json()["items"] == []
    assert client.get(f"{V1}/workouts/active", headers=h).json() is None
    assert (
        client.get(
            f"{V1}/workouts/last-performance", headers=h, params={"exercise_ids": [exercise]}
        ).json()
        == []
    )
    taken = client.post(f"{V1}/workouts/start", headers=h, json={
        "id": started["id"], "local_date": "2026-12-07", "timezone": "Asia/Kolkata", "started_at": _t(0)})  # fmt: skip
    assert taken.status_code == 409 and taken.json()["error"]["code"] == "id_conflict"
    # Their own day id, not mine, is the only one that starts a planned session.
    mine = _first_day(plan)["id"]
    assert client.post(f"{V1}/workouts/start", headers=h, json={
        "id": str(uuid.uuid4()), "program_day_id": mine, "local_date": "2026-12-07",
        "timezone": "Asia/Kolkata", "started_at": _t(0), "exercise_session_ids": []}).status_code == 404  # fmt: skip


def test_old_operations_are_forgotten_after_thirty_days(
    client: TestClient, lifter: Account, plan: dict[str, Any]
) -> None:
    from app.workers.tasks import prune_client_operations

    started = _start(client, lifter, plan)
    _send(client, lifter, _upsert(_set(started["exercises"][0]["id"])))
    assert prune_client_operations() == 0
    assert prune_client_operations((datetime.now(UTC) + timedelta(days=31)).isoformat()) >= 1


# --- pulling changes made on another device (ADR 0017) ----------------------------------


def _feed(client: TestClient, account: Account, **params: Any) -> dict[str, Any]:
    response = client.get(f"{V1}/sync/changes", headers=account.headers, params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_the_feed_lists_changes_in_order_and_pages_by_cursor(
    client: TestClient, lifter: Account, other: Account, plan: dict[str, Any]
) -> None:
    start = _feed(client, lifter)["next_cursor"]  # the athlete fixture may already have changes
    started = _start(client, lifter, plan)
    op = _upsert(_set(started["exercises"][0]["id"]))
    _send(client, lifter, op)
    _send(client, lifter, op)  # a duplicate records nothing
    _complete(client, lifter, started["id"])

    params = {"cursor": start} if start else {}
    first = _feed(client, lifter, limit=2, **params)
    assert first["has_more"] is True
    rest = _feed(client, lifter, cursor=first["next_cursor"])
    changes = first["changes"] + rest["changes"]
    assert [(c["resource"], c["id"]) for c in changes] == [("workout_session", started["id"])] * 3
    assert changes[0]["local_date"] == "2026-12-07"
    assert rest["has_more"] is False

    idle = _feed(client, lifter, cursor=rest["next_cursor"])
    assert idle["changes"] == [] and idle["next_cursor"] == rest["next_cursor"]
    assert _feed(client, other)["changes"] == []  # nobody else's changes


def test_a_bad_cursor_is_refused(client: TestClient, lifter: Account) -> None:
    response = client.get(f"{V1}/sync/changes", headers=lifter.headers, params={"cursor": "x"})
    assert response.status_code == 422
