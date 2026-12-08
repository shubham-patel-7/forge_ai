"""Release journey (DRAFT §24, docs/release-checklist.md): one new account through all 15 steps,
against real PostgreSQL, one block per step. The same journey is walked by hand on a phone."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.modules.foods import off
from tests.integration.conftest import onboard, register
from tests.integration.test_coach import TODAY, TZ, _ask, _eat, _goal, _rice, _start_today
from tests.integration.test_export_delete import _download
from tests.integration.test_library_and_programs import _generate, _ids, _own
from tests.integration.test_profile import _assessment, _screen
from tests.integration.test_progression import _recs, _rep_exercise
from tests.integration.test_workouts import _complete, _get, _send, _set, _upsert

V1 = "/api/v1"


def _op(kind: str, **fields: Any) -> dict[str, Any]:
    return {"op": kind, "client_op_id": str(uuid.uuid4()),
            "client_updated_at": "2026-12-07T09:00:05+00:00"} | fields  # fmt: skip


def test_the_release_journey(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Register.
    me = register(client)
    h = me.headers
    assert client.get(f"{V1}/users/me", headers=h).json()["email"] == me.email

    # 2. Consent: recorded at registration, with the document version.
    consents = client.get(f"{V1}/users/me/consents", headers=h).json()
    assert {(c["purpose"], c["granted"]) for c in consents} >= {
        ("terms", True), ("health_data", True)
    }  # fmt: skip

    # 3. Safety screening: all clear.
    screened = _screen(client, me, "parq", "parq-style-1", [False] * 7)
    assert screened.status_code in (200, 201), screened.text

    # 4. Profile, first weigh-in and the assessment.
    onboard(client, me, experience_level="intermediate", training_age_months=24)
    assessment = _assessment(client, me)
    assert assessment["bmr_kcal"]["source"] == "estimated" and assessment["bmi_category"]  # rule 8

    # 5. Equipment: a full gym.
    _own(client, me, list(_ids(client, me)))

    # 6. Generate a programme and make it active.
    program = _generate(client, me, goal="muscle_gain")["program"]
    active = client.post(f"{V1}/programs/{program['id']}/activate", headers=h)
    assert active.status_code == 200, active.text

    # 7. Readiness check-in.
    body = {"timezone": TZ, "sleep_hours": 8, "sleep_quality": 4, "fatigue": 2, "soreness": 2}
    readiness = client.put(f"{V1}/recovery/logs/{TODAY.isoformat()}", headers=h, json=body)
    assert readiness.status_code == 200 and readiness.json()["readiness"] != "poor"

    # 8. Log a workout offline, then sync: the queued batch lands, and a resend changes nothing.
    started = _start_today(client, me, active.json())
    ex = _rep_exercise(started)
    p = ex["prescription_snapshot"]
    queued = [_upsert(_set(ex["id"], i, reps=p["rep_max"], load_kg=60, rir=p.get("rir_target")))
              for i in range(p["sets"])]  # fmt: skip
    assert {r["result"] for r in _send(client, me, *queued)} == {"applied"}
    assert {r["result"] for r in _send(client, me, *queued)} == {"duplicate"}
    feed = client.get(f"{V1}/sync/changes", headers=h).json()
    assert any(c["resource"] == "workout_session" and c["id"] == started["id"]
               for c in feed["changes"])  # fmt: skip

    # 9. Swap another exercise; the planned one is kept (rule 6).
    other = next(e for e in started["exercises"] if e["id"] != ex["id"])
    swap_to = next(
        i for i in client.get(f"{V1}/exercises", headers=h, params={"q": "squat"}).json()["items"]
        if i["id"] != other["planned_exercise"]["id"]
    )  # fmt: skip
    swap = _op("swap_exercise", exercise_session_id=other["id"],
               performed_exercise_id=swap_to["id"], reason="bench was taken")  # fmt: skip
    assert _send(client, me, swap)[0]["result"] == "applied"
    swapped = next(
        e for e in _get(client, me, started["id"])["exercises"] if e["id"] == other["id"]
    )
    assert swapped["planned_exercise"]["id"] == other["planned_exercise"]["id"]
    assert swapped["performed_exercise"]["id"] == swap_to["id"]

    # 10. Finish: a recommendation with a reason, and records.
    _complete(client, me, started["id"])
    (rec,) = _recs(client, me, ex["performed_exercise"]["id"])
    assert rec["id"] is not None and rec["reason"]
    records = client.get(f"{V1}/progression/records", headers=h,
                         params={"workout_session_id": started["id"]}).json()  # fmt: skip
    assert records

    # 11. Goal and targets.
    goal = _goal(client, me)
    assert goal["targets"]["calories_kcal"] > 0 and goal["targets"]["protein_g"] > 0

    # 12. Food by search and by barcode (Open Food Facts stubbed: CI never calls out).
    _eat(client, me, _rice(client, me)["id"], 200)

    async def found(code: str) -> off.Product:
        return off.Product("Masala oats", "Brand", 380, 12, 7, 64, 9, 40, ("gluten",))

    monkeypatch.setattr(off, "lookup", found)
    scanned = client.get(f"{V1}/foods/barcode/8901234567999", headers=h).json()
    _eat(client, me, scanned["id"], 40)
    day = client.get(f"{V1}/nutrition/food-log", headers=h,
                     params={"local_date": TODAY.isoformat()}).json()  # fmt: skip
    assert len(day["entries"]) == 2 and day["totals"]["calories_kcal"] > 0

    # 13. A second weigh-in: a trend appears, and maintenance waits for more data.
    earlier = (TODAY - timedelta(days=3)).isoformat()
    client.post(f"{V1}/nutrition/weight-log", headers=h,
                json={"local_date": earlier, "timezone": TZ, "weight_kg": 81})  # fmt: skip
    weights = client.get(f"{V1}/nutrition/weight-log", headers=h).json()["items"]
    assert any(w["trend_weight_kg"] is not None for w in weights)
    assert client.get(f"{V1}/nutrition/maintenance", headers=h).json()["status"] == (
        "insufficient_data"
    )

    # 14. Ask the coach mid-workout; its swap proposal changes nothing until confirmed.
    live = _start_today(client, me, active.json())
    first = live["exercises"][0]
    reply = _ask(client, me, f"The {first['performed_exercise']['name']} is taken, what else?")
    (action,) = reply["reply"]["proposed_actions"]
    confirmed = client.post(f"{V1}/coach/actions/{action['id']}/confirm", headers=h)
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "confirmed"
    now = _get(client, me, live["id"])["exercises"][0]
    assert now["performed_exercise"]["id"] == action["payload"]["performed_exercise_id"]

    # 15. Export everything, then delete the account.
    job = client.post(f"{V1}/users/me/export", headers=h).json()
    url = client.get(f"{V1}/users/me/export/{job['job_id']}", headers=h).json()["download_url"]
    tables = _download(url)["tables"]
    for table in ("workout_sessions", "food_logs", "weight_logs", "recovery_logs", "consents"):
        assert tables[table], f"{table} missing from the export"
    assert client.delete(f"{V1}/users/me", headers=h).status_code == 202
    assert client.get(f"{V1}/users/me", headers=h).status_code == 401
