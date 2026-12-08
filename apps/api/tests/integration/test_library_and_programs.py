"""M2 exit criteria and rule 4, against real PostgreSQL."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from tests.integration.conftest import Account, onboard, register

V1 = "/api/v1"
HOME = ["dumbbell", "bench", "resistance_band"]  # no track, box or medicine ball


def _ids(client: TestClient, account: Account) -> dict[str, str]:
    items = client.get(f"{V1}/equipment", headers=account.headers).json()
    return {i["slug"]: i["id"] for i in items}


def _own(client: TestClient, account: Account, slugs: list[str]) -> None:
    ids = _ids(client, account)
    body = {"items": [{"equipment_id": ids[s], "state": "available"} for s in slugs]}
    response = client.put(f"{V1}/equipment/profile", headers=account.headers, json=body)
    assert response.status_code == 200, response.text


def _athlete(client: TestClient, equipment: list[str] | None = None, **profile: Any) -> Account:
    account = register(client)
    onboard(
        client,
        account,
        **({"experience_level": "intermediate", "training_age_months": 24} | profile),  # type: ignore[arg-type]
    )
    _own(client, account, equipment if equipment is not None else list(_ids(client, account)))
    return account


def _slots(program: dict[str, Any]) -> list[dict[str, Any]]:
    weeks = program["current_version"]["weeks"]
    return [s for w in weeks for d in w["days"] for s in d["slots"]]


def _library_start(client: TestClient, account: Account) -> dict[str, Any]:
    (block,) = client.get(f"{V1}/programs/library", headers=account.headers).json()
    response = client.post(f"{V1}/programs/library/{block['id']}/start", headers=account.headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _generate(client: TestClient, account: Account, **over: Any) -> dict[str, Any]:
    body = {
        "goal": "muscle_gain",
        "experience_level": "intermediate",
        "days_per_week": 3,
        "session_duration_min": 45,
    } | over
    response = client.post(f"{V1}/programs/generate", headers=account.headers, json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def _as_write(program: dict[str, Any]) -> dict[str, Any]:
    """What the app sends back after editing: every resolved exercise pinned."""
    return {
        "name": program["name"],
        "category": program["category"],
        "weeks": [
            {
                k: w[k]
                for k in (
                    "week_number",
                    "phase_name",
                    "volume_multiplier",
                    "is_planned_deload",
                    "intensity_band",
                    "focus",
                    "notes",
                )
            }
            | {
                "days": [
                    {k: d[k] for k in ("day_index", "title", "intensity_tag", "optional")}
                    | {
                        "slots": [
                            {
                                k: s[k]
                                for k in (
                                    "intent",
                                    "category",
                                    "allowed_patterns",
                                    "logging_modality",
                                )
                            }
                            | {
                                "prescription": {
                                    k: v for k, v in s["prescription"].items() if v is not None
                                },
                                "exercise_id": s["resolved_exercise"]["id"],
                            }
                            for s in d["slots"]
                        ]
                    }
                    for d in w["days"]
                ]
            }
            for w in program["current_version"]["weeks"]
        ],
    }


# --- Library ---------------------------------------------------------------------------


def test_search_filters_typos_and_paging(client: TestClient) -> None:
    account = _athlete(client, HOME)
    h = account.headers
    typo = client.get(f"{V1}/exercises", headers=h, params={"q": "dumbell bench"}).json()["items"]
    assert "Dumbbell bench press" in [i["name"] for i in typo]
    assert all(i["review_status"] == "draft" for i in typo)

    params: dict[str, Any] = {"muscle": "chest", "available_only": True, "limit": 3}
    page = client.get(f"{V1}/exercises", headers=h, params=params).json()
    seen = list(page["items"])
    while page["next_cursor"]:
        page = client.get(
            f"{V1}/exercises", headers=h, params=params | {"cursor": page["next_cursor"]}
        ).json()
        seen += page["items"]
    names = [i["name"] for i in seen]
    assert len(names) == len(set(names)) and "Push-up" in names
    assert "Barbell bench press" not in names and "Parallel bar dip" not in names

    detail = client.get(f"{V1}/exercises/{seen[0]['id']}", headers=h).json()
    assert 1 <= len(detail["cues"]) <= 3 and detail["media"] == []
    assert detail["data_source"] == "FORGE original" and "Draft" in detail["attribution"]


def test_draft_content_is_hidden_outside_local_and_test(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = _athlete(client)
    monkeypatch.setattr(get_settings(), "environment", "staging")
    assert client.get(f"{V1}/exercises", headers=account.headers).json()["items"] == []
    response = client.post(
        f"{V1}/programs/generate",
        headers=account.headers,
        json={"goal": "maintenance", "experience_level": "intermediate", "days_per_week": 3,
              "session_duration_min": 45},
    )  # fmt: skip
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "library_unavailable"


def test_data_sources_are_public(client: TestClient) -> None:
    sources = {s["name"]: s for s in client.get(f"{V1}/data-sources").json()}
    assert "FORGE original" in sources
    assert all(s["licence"] and s["attribution_text"] for s in sources.values())


def test_custom_exercises_are_private_and_not_duplicates(client: TestClient) -> None:
    a, b = _athlete(client), _athlete(client)
    body = {
        "id": str(uuid.uuid4()),
        "name": "My odd carry",
        "logging_modality": "timed",
        "primary_pattern": "carry",
        "muscles": [{"muscle": "abs", "activation": 1, "role": "primary"}],
        "equipment": ["dumbbell"],
        "notes": "private note 7431",
    }
    created = client.post(f"{V1}/exercises", headers=a.headers, json=body)
    assert created.status_code == 201, created.text
    assert created.json()["review_status"] == "custom"
    assert client.post(f"{V1}/exercises", headers=a.headers, json=body).status_code == 201  # retry

    clash = body | {"id": str(uuid.uuid4()), "name": "push-up"}
    refused = client.post(f"{V1}/exercises", headers=a.headers, json=clash)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "duplicate_exercise"

    url = f"{V1}/exercises/{body['id']}"
    assert client.get(url, headers=b.headers).status_code == 404
    assert client.patch(url, headers=b.headers, json={"name": "Taken"}).status_code == 404
    assert client.delete(url, headers=b.headers).status_code == 404
    assert client.put(f"{url}/favourite", headers=b.headers, json={}).status_code == 404
    listing = client.get(f"{V1}/exercises", headers=b.headers, params={"q": "odd carry"}).json()
    assert "My odd carry" not in [i["name"] for i in listing["items"]]

    assert client.put(f"{url}/favourite", headers=a.headers, json={}).status_code == 204
    favourites = client.get(f"{V1}/exercises", headers=a.headers, params={"favourites_only": True})
    assert [i["name"] for i in favourites.json()["items"]] == ["My odd carry"]
    assert client.delete(url, headers=a.headers).status_code == 204
    assert client.get(url, headers=a.headers).status_code == 404


# --- Programmes ------------------------------------------------------------------------


@pytest.mark.parametrize("equipment", [None, HOME], ids=["full gym", "home"])
def test_reference_block_resolves(client: TestClient, equipment: list[str] | None) -> None:
    program = _library_start(client, _athlete(client, equipment))
    assert program["duration_weeks"] == 4
    assert program["current_version"]["weeks"][3]["is_planned_deload"]
    for slot in _slots(program):
        exercise = slot["resolved_exercise"]
        assert exercise, slot["intent"]
        if equipment:
            assert not {"track", "box", "medicine_ball", "barbell"} & set(
                exercise["equipment"]
            ) or (set(exercise["equipment"]) & set(equipment))
        if slot["quality_over_fatigue"]:
            assert slot["prescription"]["rir_target"] is None


def test_generated_plan_respects_equipment_days_and_duration(client: TestClient) -> None:
    account = _athlete(client, HOME, experience_level="beginner")
    result = _generate(client, account, experience_level="beginner", days_per_week=6)
    program = result["program"]
    assert program["days_per_week"] == 4 and program["status"] == "draft"
    assert any("limit for beginner" in a for a in result["adjustments"])
    for week in program["current_version"]["weeks"]:
        assert [d["day_index"] for d in week["days"]] == list(range(7))
        for day in week["days"]:
            assert (day["estimated_duration_min"] or 0) <= 45
            for slot in day["slots"]:
                needed = slot["resolved_exercise"]["equipment"]
                assert not needed or set(needed) & set(HOME), needed
                assert (
                    slot["prescription"]["rest_s"] is not None or slot["prescription"]["duration_s"]
                )


def test_editing_creates_a_version_and_leaves_the_old_one_alone(client: TestClient) -> None:
    account = _athlete(client)
    program = _generate(client, account)["program"]
    url = f"{V1}/programs/{program['id']}"
    before = client.get(f"{url}/versions", headers=account.headers).json()

    write = _as_write(program)
    day = next(d for d in write["weeks"][0]["days"] if d["slots"])
    removed = day["slots"].pop()
    day["slots"].reverse()
    edited = client.patch(url, headers=account.headers, json=write)
    assert edited.status_code == 200, edited.text
    assert edited.json()["current_version_number"] == 2

    after = client.get(f"{url}/versions", headers=account.headers).json()
    assert len(after) == 2 and after[0] == before[0]
    new_day = next(d for d in after[1]["weeks"][0]["days"] if d["slots"])
    assert removed["intent"] not in [s["intent"] for s in new_day["slots"]]
    one = client.get(f"{url}/versions/{after[0]['id']}", headers=account.headers).json()
    assert one == before[0]


def test_edits_obey_the_safety_rules(client: TestClient) -> None:
    account = _athlete(client)
    program = _library_start(client, account)
    url = f"{V1}/programs/{program['id']}"
    write = _as_write(program)
    slots = [s for w in write["weeks"] for d in w["days"] for s in d["slots"]]
    speed = next(s for s in slots if s["category"] == "speed_power")
    speed["prescription"]["rir_target"] = 0
    refused = client.patch(url, headers=account.headers, json=write)
    assert refused.json()["error"]["code"] == "unsafe_prescription"

    client.put(f"{V1}/profile/limitations", headers=account.headers, json={"active": ["knee"]})
    del speed["prescription"]["rir_target"]
    refused = client.patch(url, headers=account.headers, json=write)
    assert refused.status_code == 422 and "cannot be used" in refused.json()["error"]["message"]


def test_activate_today_and_one_active_plan(client: TestClient) -> None:
    account = _athlete(client)
    h = account.headers
    first = _library_start(client, account)
    second = _generate(client, account)["program"]
    today = date.today()
    params = {"local_date": today.isoformat(), "timezone": "Asia/Kolkata"}
    assert client.get(f"{V1}/workouts/today", headers=h, params=params).json()["kind"] == (
        "no_active_program"
    )
    client.post(f"{V1}/programs/{second['id']}/activate", headers=h)
    client.post(f"{V1}/programs/{first['id']}/activate", headers=h)
    statuses = {
        p["id"]: p["status"] for p in client.get(f"{V1}/programs", headers=h).json()["items"]
    }
    assert statuses == {first["id"]: "active", second["id"]: "draft"}

    monday = today - timedelta(days=today.weekday())
    kinds = []
    for offset in range(7):
        got = client.get(
            f"{V1}/workouts/today",
            headers=h,
            params=params | {"local_date": (monday + timedelta(days=offset)).isoformat()},
        ).json()
        assert got["week_number"] == 1
        kinds.append(got["kind"])
    assert kinds == ["training"] * 5 + ["play", "rest"]
    later = params | {"local_date": (monday + timedelta(weeks=6)).isoformat()}
    assert (
        "finished"
        in client.get(f"{V1}/workouts/today", headers=h, params=later).json()["spacing_flags"][0]
    )


def test_a_positive_health_check_blocks_intense_plans(client: TestClient) -> None:
    account = _athlete(client)
    h = account.headers
    intense = _library_start(client, account)
    client.post(f"{V1}/programs/{intense['id']}/activate", headers=h)
    client.post(
        f"{V1}/profile/screening",
        headers=h,
        json={
            "kind": "parq",
            "questionnaire_version": "parq-style-1",
            "answers": [True] + [False] * 6,
        },
    )
    params = {"local_date": date.today().isoformat(), "timezone": "Asia/Kolkata"}
    paused = client.get(f"{V1}/workouts/today", headers=h, params=params).json()
    assert paused["day"] is None and "paused" in paused["spacing_flags"][0]
    refused = client.post(f"{V1}/programs/{intense['id']}/activate", headers=h)
    assert refused.json()["error"]["code"] == "low_intensity_only"

    gentle = _generate(client, account, goal="athletic_performance")["program"]
    assert all(s["category"] != "speed_power" for s in _slots(gentle))
    assert client.post(f"{V1}/programs/{gentle['id']}/activate", headers=h).status_code == 200


def test_programmes_and_equipment_are_private(client: TestClient) -> None:
    a, b = _athlete(client, HOME), register(client)
    onboard(client, b)
    program = _generate(client, a)["program"]
    url = f"{V1}/programs/{program['id']}"
    version = program["current_version"]["id"]
    for method, path in [
        ("GET", url),
        ("GET", f"{url}/versions"),
        ("GET", f"{url}/versions/{version}"),
        ("POST", f"{url}/activate"),
        ("DELETE", url),
    ]:
        assert client.request(method, path, headers=b.headers).status_code == 404, path
    assert client.patch(url, headers=b.headers, json=_as_write(program)).status_code == 404
    assert client.get(f"{V1}/programs", headers=b.headers).json()["items"] == []
    assert client.get(f"{V1}/equipment/profile", headers=b.headers).json()["items"] == []
    assert client.delete(url, headers=a.headers).status_code == 204
    assert client.get(url, headers=a.headers).status_code == 404


def test_export_includes_programmes_and_custom_exercises(client: TestClient) -> None:
    account = _athlete(client, HOME)
    _generate(client, account)
    job = client.post(f"{V1}/users/me/export", headers=account.headers).json()
    import json
    import urllib.request

    with urllib.request.urlopen(job["download_url"], timeout=10) as response:
        tables = json.loads(response.read())["tables"]
    assert tables["training_programs"] and tables["template_slots"] and tables["user_equipment"]
