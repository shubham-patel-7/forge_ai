"""M4: equipment states, "not accessible today", and `POST /exercises/alternatives`."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from tests.integration.conftest import Account, onboard, register

V1 = "/api/v1"
TZ = "Asia/Kolkata"


def _today() -> str:
    return datetime.now(ZoneInfo(TZ)).date().isoformat()


def _ids(client: TestClient, account: Account) -> dict[str, str]:
    return {
        i["slug"]: i["id"] for i in client.get(f"{V1}/equipment", headers=account.headers).json()
    }


def _own(client: TestClient, account: Account, states: dict[str, str]) -> None:
    ids = _ids(client, account)
    body = {"items": [{"equipment_id": ids[s], "state": st} for s, st in states.items()]}
    response = client.put(f"{V1}/equipment/profile", headers=account.headers, json=body)
    assert response.status_code == 200, response.text


def _lifter(client: TestClient, states: dict[str, str] | None = None) -> Account:
    account = register(client, timezone=TZ)
    onboard(client, account, experience_level="intermediate", training_age_months=24)
    _own(
        client,
        account,
        states if states is not None else dict.fromkeys(_ids(client, account), "available"),
    )
    return account


def _exercise(client: TestClient, account: Account, name: str) -> dict[str, Any]:
    found = client.get(f"{V1}/exercises", headers=account.headers, params={"q": name}).json()
    item: dict[str, Any] = next(i for i in found["items"] if i["name"] == name)
    return item


def _alternatives(client: TestClient, account: Account, name: str, **over: Any) -> Any:
    body = {"exercise_id": _exercise(client, account, name)["id"]} | over
    return client.post(f"{V1}/exercises/alternatives", headers=account.headers, json=body)


def _names(response: Any) -> list[str]:
    assert response.status_code == 200, response.text
    return [a["exercise"]["name"] for a in response.json()["alternatives"]]


def _free_workout(client: TestClient, account: Account) -> str:
    body = {
        "id": str(uuid.uuid4()),
        "local_date": _today(),
        "timezone": TZ,
        "started_at": datetime.now(UTC).isoformat(),
        "exercise_session_ids": [],
    }
    response = client.post(f"{V1}/workouts/start", headers=account.headers, json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


# --- equipment states ------------------------------------------------------------------


def test_the_five_states_are_stored_and_returned(client: TestClient) -> None:
    states = {
        "dumbbell": "available",
        "bench": "limited",
        "cable": "busy",
        "barbell": "occasional",
        "sled": "unavailable",
    }
    account = _lifter(client, states)
    ids = {v: k for k, v in _ids(client, account).items()}
    got = client.get(f"{V1}/equipment/profile", headers=account.headers).json()["items"]
    assert {ids[i["equipment_id"]]: i["state"] for i in got} == states


def test_an_unknown_state_or_equipment_is_refused(client: TestClient, account: Account) -> None:
    ids = _ids(client, account)
    bad_state = {"items": [{"equipment_id": ids["bench"], "state": "broken"}]}
    assert (
        client.put(f"{V1}/equipment/profile", headers=account.headers, json=bad_state).status_code
        == 422
    )
    bad_id = {"items": [{"equipment_id": str(uuid.uuid4()), "state": "available"}]}
    response = client.put(f"{V1}/equipment/profile", headers=account.headers, json=bad_id)
    assert response.json()["error"]["code"] == "unknown_equipment"


def test_search_only_counts_equipment_usable_now(client: TestClient) -> None:
    account = _lifter(client, {"dumbbell": "occasional", "cable": "unavailable"})
    params = {"available_only": "true", "q": "curl"}
    names = {
        i["name"]
        for i in client.get(f"{V1}/exercises", headers=account.headers, params=params).json()[
            "items"
        ]
    }
    assert "Dumbbell curl" in names
    assert "Cable curl" not in names


def test_plans_never_rely_on_occasional_equipment(client: TestClient) -> None:
    account = _lifter(
        client, {"dumbbell": "occasional", "bench": "available", "resistance_band": "available"}
    )
    response = client.post(
        f"{V1}/programs/generate",
        headers=account.headers,
        json={
            "goal": "muscle_gain",
            "experience_level": "intermediate",
            "days_per_week": 3,
            "session_duration_min": 45,
        },
    )
    assert response.status_code == 201, response.text
    weeks = response.json()["program"]["current_version"]["weeks"]
    for slot in (s for w in weeks for d in w["days"] for s in d["slots"]):
        if slot["resolved_exercise"]:
            assert "dumbbell" not in slot["resolved_exercise"]["equipment"], slot[
                "resolved_exercise"
            ]


# --- alternatives ----------------------------------------------------------------------


def test_alternatives_are_labelled_and_explained(client: TestClient) -> None:
    states = dict.fromkeys(_ids(client, register(client)), "available") | {"barbell": "unavailable"}
    account = _lifter(client, states)
    response = _alternatives(client, account, "Barbell bench press")
    body = response.json()
    assert body["status"] == "ok" and body["engine_version"] == "alternatives-1"
    assert 3 <= len(body["alternatives"]) <= 5
    assert {"Dumbbell bench press", "Machine chest press"} & set(_names(response)[:3])
    for item in body["alternatives"]:
        assert item["fidelity"] in ("close", "partial", "loose")
        assert item["score"] < 1 and item["differences"] and item["explanation"]
        assert item["expert_reviewed"] is False  # nothing is reviewed yet
        assert "barbell" not in item["exercise"]["equipment"]


def test_curated_wording_is_used_for_a_known_pair(client: TestClient) -> None:
    account = _lifter(client, {})
    body = _alternatives(client, account, "Barbell bench press").json()
    push_up = next(a for a in body["alternatives"] if a["exercise"]["name"] == "Push-up")
    assert push_up["differences"][0] == "Load limited to your bodyweight"
    assert push_up["fidelity"] == "partial"


def test_not_accessible_today_is_respected(client: TestClient) -> None:
    account = _lifter(client)
    ids = _ids(client, account)
    session_id = _free_workout(client, account)
    body = {
        "local_date": _today(),
        "workout_session_id": session_id,
        "not_accessible": [ids["dumbbell"], ids["barbell"]],
    }
    response = client.put(f"{V1}/equipment/overrides", headers=account.headers, json=body)
    assert response.status_code == 200, response.text
    for item in _alternatives(
        client, account, "Barbell bench press", workout_session_id=session_id
    ).json()["alternatives"]:
        assert not {"dumbbell", "barbell"} & set(item["exercise"]["equipment"])
    # the request can also name equipment missing right now
    names = _names(
        _alternatives(client, account, "Lat pulldown", unavailable_equipment=["pull_up_bar"])
    )
    assert "Pull-up" not in names


def test_overrides_are_checked(client: TestClient) -> None:
    account = _lifter(client)
    far = (datetime.now(ZoneInfo(TZ)).date() + timedelta(days=5)).isoformat()
    bad_date = client.put(
        f"{V1}/equipment/overrides",
        headers=account.headers,
        json={"local_date": far, "not_accessible": []},
    )
    assert bad_date.json()["error"]["code"] == "invalid_date"
    bad_id = client.put(
        f"{V1}/equipment/overrides",
        headers=account.headers,
        json={"local_date": _today(), "not_accessible": [str(uuid.uuid4())]},
    )
    assert bad_id.json()["error"]["code"] == "unknown_equipment"


def test_no_comparable_option_is_honest(client: TestClient) -> None:
    account = _lifter(client, {})
    body = _alternatives(client, account, "Dumbbell lateral raise").json()
    assert body["status"] == "no_comparable_option" and body["alternatives"] == []


def test_onboarding_comes_first(client: TestClient, account: Account) -> None:
    response = _alternatives(client, account, "Barbell bench press")
    assert response.status_code == 409


# --- rule 4 ----------------------------------------------------------------------------


def test_another_users_workout_and_exercise_are_invisible(client: TestClient) -> None:
    a, b = _lifter(client), _lifter(client)
    session_id = _free_workout(client, a)
    custom = client.post(
        f"{V1}/exercises",
        headers=a.headers,
        json={
            "name": "My odd press",
            "logging_modality": "load_reps",
            "primary_pattern": "horizontal_push",
            "muscles": [{"muscle": "chest", "activation": 1, "role": "primary"}],
        },
    )
    assert custom.status_code == 201, custom.text

    override = {"local_date": _today(), "workout_session_id": session_id, "not_accessible": []}
    assert (
        client.put(f"{V1}/equipment/overrides", headers=b.headers, json=override).status_code == 404
    )
    bench = _exercise(client, b, "Barbell bench press")["id"]
    foreign = client.post(
        f"{V1}/exercises/alternatives",
        headers=b.headers,
        json={"exercise_id": bench, "workout_session_id": session_id},
    )
    assert foreign.status_code == 404
    hidden = client.post(
        f"{V1}/exercises/alternatives", headers=b.headers, json={"exercise_id": custom.json()["id"]}
    )
    assert hidden.status_code == 404


def test_one_users_overrides_never_touch_another(client: TestClient) -> None:
    a, b = _lifter(client), _lifter(client)
    ids = _ids(client, b)
    client.put(
        f"{V1}/equipment/overrides",
        headers=b.headers,
        json={"local_date": _today(), "not_accessible": [ids["dumbbell"]]},
    )
    names = _names(_alternatives(client, a, "Barbell bench press"))
    assert "Dumbbell bench press" in names
