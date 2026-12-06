from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.db.session import get_sync_engine
from tests.integration.conftest import PROFILE, Account, onboard

V1 = "/api/v1"
TODAY = date.today().isoformat()


def _screen(
    client: TestClient,
    account: Account,
    kind: str,
    version: str,
    answers: list[bool],
    **over: Any,
) -> Response:
    return client.post(
        f"{V1}/profile/screening",
        headers=account.headers,
        json={"kind": kind, "questionnaire_version": version, "answers": answers} | over,
    )


def _measure(
    client: TestClient, account: Account, metric: str, value: float, **over: Any
) -> Response:
    body = {
        "local_date": TODAY,
        "timezone": "Asia/Kolkata",
        "metric": metric,
        "value": value,
        "source": "user_entered",
    }
    return client.put(f"{V1}/profile/measurements", headers=account.headers, json=body | over)


def _assessment(client: TestClient, account: Account) -> dict[str, Any]:
    response = client.get(f"{V1}/profile/assessment", headers=account.headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


# --- Onboarding and the assessment (M1 exit criterion) ----------------------------------


def test_profile_does_not_exist_until_onboarding(client: TestClient, account: Account) -> None:
    response = client.get(f"{V1}/profile", headers=account.headers)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "profile_not_found"
    assert response.json()["error"]["details"] == {
        "date_of_birth": PROFILE["date_of_birth"],
        "timezone": "Asia/Kolkata",
    }


def test_new_user_completes_onboarding_and_sees_the_golden_assessment(
    client: TestClient, account: Account
) -> None:
    """Science spec §9: male, 80 kg, 175 cm, 25 y, activity 1.55."""
    onboard(client, account)
    _measure(client, account, "waist_cm", 85)
    _measure(client, account, "neck_cm", 38)
    assert client.get(f"{V1}/profile", headers=account.headers).json() == PROFILE | {
        "height_cm": 175.0
    }

    result = _assessment(client, account)
    assert result["missing_inputs"] == []
    assert result["safety_notices"] == []

    assert result["bmi"]["value"] == 26.12  # 80 / 1.75^2
    assert result["bmi"]["source"] == "calculated"
    assert "muscle" in result["bmi"]["caveat"]
    assert result["bmi_category"] == "overweight"

    assert result["bmr_kcal"]["value"] == 1773.75  # 10*80 + 6.25*175 - 5*25 + 5
    assert result["bmr_kcal"]["source"] == "estimated"
    assert result["bmr_kcal"]["formula_name"] == "mifflin_st_jeor"
    assert result["bmr_kcal"]["formula_version"]

    assert result["tdee_kcal"]["value"] == 2749.31  # 1773.75 * 1.55
    assert result["tdee_kcal"]["source"] == "estimated"
    assert "not added on top" in result["tdee_kcal"]["caveat"]

    assert result["whtr"]["value"] == 0.4857
    assert result["whtr_band"] == "below_threshold"
    assert result["body_fat_pct"]["value"] == pytest.approx(16.94, abs=0.05)
    assert result["body_fat_pct"]["source"] == "estimated"
    assert result["lean_mass_kg"]["source"] == "estimated"
    assert "not medical advice" in result["disclaimer"]


def test_missing_inputs_are_reported_not_guessed(client: TestClient, account: Account) -> None:
    result = _assessment(client, account)  # registered, nothing else entered
    for metric in ("bmi", "bmr_kcal", "tdee_kcal", "whtr", "body_fat_pct"):
        assert result[metric] is None
    named = {entry.split(":")[0] for entry in result["missing_inputs"]}
    assert {"weight_kg", "height_cm", "sex_for_equations", "activity_level"} <= named


def test_bmi_cutoffs_follow_the_preference(client: TestClient, account: Account) -> None:
    onboard(client, account, weight_kg=72)  # BMI 23.51
    assert _assessment(client, account)["bmi_category"] == "healthy"
    prefs = client.get(f"{V1}/users/me/preferences", headers=account.headers).json()
    client.put(
        f"{V1}/users/me/preferences",
        headers=account.headers,
        json=prefs | {"bmi_cutoff_set": "asian"},
    )
    assert _assessment(client, account)["bmi_category"] == "overweight"


def test_katch_mcardle_needs_a_real_body_fat_value(client: TestClient, account: Account) -> None:
    onboard(client, account)
    prefs = client.get(f"{V1}/users/me/preferences", headers=account.headers).json()
    client.put(
        f"{V1}/users/me/preferences",
        headers=account.headers,
        json=prefs | {"bmr_equation": "katch_mcardle"},
    )

    fallback = _assessment(client, account)["bmr_kcal"]
    assert fallback["formula_name"] == "mifflin_st_jeor"
    assert "Katch-McArdle" in fallback["caveat"]

    _measure(client, account, "body_fat_pct", 20, source="measured")
    chosen = _assessment(client, account)
    assert chosen["bmr_kcal"]["formula_name"] == "katch_mcardle"
    assert chosen["bmr_kcal"]["value"] == 1752.4  # 370 + 21.6 * (80 * 0.8)
    assert chosen["body_fat_pct"]["source"] == "measured"
    assert chosen["lean_mass_kg"] == chosen["lean_mass_kg"] | {"value": 64.0, "source": "measured"}


def test_each_shown_value_is_snapshotted_once(
    client: TestClient, account: Account, db: Session
) -> None:
    onboard(client, account)
    count = text(
        "select count(*) from assessment_snapshots s "
        "join users u on u.id = s.user_id where u.email = :e"
    )
    _assessment(client, account)
    first = db.execute(count, {"e": account.email}).scalar_one()
    _assessment(client, account)
    assert db.execute(count, {"e": account.email}).scalar_one() == first == 3  # bmi, bmr, tdee

    client.post(
        f"{V1}/nutrition/weight-log",
        headers=account.headers,
        json={"local_date": TODAY, "timezone": "Asia/Kolkata", "weight_kg": 81},
    )
    _assessment(client, account)
    assert db.execute(count, {"e": account.email}).scalar_one() == 6, "new values, old ones kept"


def test_profile_cannot_be_edited_to_under_18(client: TestClient, account: Account) -> None:
    minor = date(date.today().year - 16, 1, 1).isoformat()
    response = client.put(
        f"{V1}/profile", headers=account.headers, json=PROFILE | {"date_of_birth": minor}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "age_restricted"


# --- Safety screening ------------------------------------------------------------------


def test_screening_stores_outcomes_and_never_answers() -> None:
    columns = {c["name"] for c in inspect(get_sync_engine()).get_columns("safety_screenings")}
    assert columns == {
        "id", "user_id", "submission_id", "kind", "outcome_flag", "acknowledged",
        "clearance_confirmed", "questionnaire_version", "completed_at", "created_at",
    }  # fmt: skip


def test_health_check_positive_limits_intensity_until_clearance(
    client: TestClient, account: Account
) -> None:
    response = _screen(client, account, "parq", "parq-style-1", [False, True] + [False] * 5)
    assert response.status_code == 201
    (result,) = response.json()
    assert result["outcome"] == "parq_positive"
    assert result["restrictions"] == ["low_intensity_only"]
    assert "doctor" in result["message"]
    assert result["acknowledged"] is False

    acknowledged = _screen(
        client, account, "parq", "parq-style-1", [False, True] + [False] * 5, acknowledged=True
    ).json()[0]
    assert acknowledged["acknowledged"] is True
    assert acknowledged["restrictions"] == ["low_intensity_only"]

    cleared = client.post(
        f"{V1}/profile/screening/clearance", headers=account.headers, json={"confirmed": True}
    )
    assert cleared.status_code == 201
    assert cleared.json()["clearance_confirmed"] is True
    assert cleared.json()["restrictions"] == []

    current = client.get(f"{V1}/profile/screening", headers=account.headers).json()
    assert [(r["kind"], r["outcome"], r["restrictions"]) for r in current] == [
        ("parq", "parq_positive", [])
    ]


def test_clearance_needs_something_to_clear(client: TestClient, account: Account) -> None:
    url = f"{V1}/profile/screening/clearance"
    assert client.post(url, headers=account.headers, json={"confirmed": True}).status_code == 409
    _screen(client, account, "parq", "parq-style-1", [False] * 7)
    assert client.post(url, headers=account.headers, json={"confirmed": True}).status_code == 409
    assert client.post(url, headers=account.headers, json={"confirmed": False}).status_code == 422


def test_positive_eating_screen_blocks_and_removes_a_weight_loss_goal(
    client: TestClient, account: Account
) -> None:
    onboard(client, account, primary_goal="fat_loss")

    response = _screen(client, account, "scoff", "scoff-style-1", [True, False, True, False, False])
    (result,) = response.json()
    assert result["outcome"] == "ed_positive"
    assert set(result["restrictions"]) == {
        "no_calorie_deficit", "no_weight_loss_goal", "no_body_weight_features"
    }  # fmt: skip
    assert "changed from fat loss to maintenance" in result["message"]
    assert "support" in result["message"]
    assert (
        client.get(f"{V1}/profile", headers=account.headers).json()["primary_goal"] == "maintenance"
    )

    refused = client.put(
        f"{V1}/profile", headers=account.headers, json=PROFILE | {"primary_goal": "fat_loss"}
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "goal_not_available"
    assert refused.json()["error"]["details"] == {"reason": "eating_screen"}

    # Body-weight numbers are hidden; the maintenance-level energy estimate stays.
    shown = _assessment(client, account)
    assert shown["bmi"] is None and shown["bmi_category"] is None and shown["body_fat_pct"] is None
    assert shown["bmr_kcal"]["value"] == 1773.75 and shown["tdee_kcal"] is not None
    assert [n["code"] for n in shown["safety_notices"]] == ["body_metrics_hidden"]


def test_one_positive_answer_on_the_eating_screen_is_clear(
    client: TestClient, account: Account
) -> None:
    (result,) = _screen(client, account, "scoff", "scoff-style-1", [True] + [False] * 4).json()
    assert (result["outcome"], result["restrictions"]) == ("clear", [])


def test_special_situations_raise_one_flag_each(client: TestClient, account: Account) -> None:
    response = _screen(
        client,
        account,
        "special_situation",
        "special-situations-1",
        [False, False, True, False, True],
    )
    results = {r["outcome"]: r for r in response.json()}
    assert set(results) == {"kidney_disease", "recent_surgery_injury"}
    assert "protein_capped" in results["kidney_disease"]["restrictions"]
    assert "2 g per kg" in results["kidney_disease"]["message"]
    assert "protein_capped" not in results["recent_surgery_injury"]["restrictions"]
    for result in results.values():
        assert {"no_auto_calorie_targets", "no_auto_protein_targets"} <= set(result["restrictions"])
        assert "clinician" in result["message"]

    # Retaking the screen replaces the current flags as a set.
    _screen(client, account, "special_situation", "special-situations-1", [False] * 5)
    current = client.get(f"{V1}/profile/screening", headers=account.headers).json()
    assert [(r["kind"], r["outcome"]) for r in current] == [("special_situation", "clear")]


@pytest.mark.parametrize(
    ("kind", "version", "answers"),
    [
        ("parq", "parq-style-1", [False] * 6),
        ("parq", "scoff-style-1", [False] * 5),
        ("scoff", "scoff-style-9", [False] * 5),
    ],
)
def test_malformed_screening_is_rejected(
    client: TestClient, account: Account, kind: str, version: str, answers: list[bool]
) -> None:
    response = _screen(client, account, kind, version, answers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_screening"


def test_underweight_cannot_choose_weight_loss(client: TestClient, account: Account) -> None:
    onboard(client, account, weight_kg=55)  # BMI 17.96 at 175 cm
    refused = client.put(
        f"{V1}/profile", headers=account.headers, json=PROFILE | {"primary_goal": "fat_loss"}
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["details"] == {"reason": "underweight"}
    notices = _assessment(client, account)["safety_notices"]
    assert [n["code"] for n in notices] == ["weight_loss_unavailable"]


def test_a_weigh_in_that_makes_the_user_underweight_pauses_the_goal(
    client: TestClient, account: Account
) -> None:
    onboard(client, account, primary_goal="fat_loss")
    client.post(
        f"{V1}/nutrition/weight-log",
        headers=account.headers,
        json={"local_date": TODAY, "timezone": "Asia/Kolkata", "weight_kg": 55},
    )
    notices = _assessment(client, account)["safety_notices"]
    assert [n["code"] for n in notices] == ["fat_loss_goal_paused"]


# --- Measurements, limitations, weigh-ins ----------------------------------------------


def test_measurement_upsert_validation_and_paging(client: TestClient, account: Account) -> None:
    assert _measure(client, account, "waist_cm", 85).status_code == 200
    assert _measure(client, account, "waist_cm", 84.5).json()["value"] == 84.5  # same day replaces
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    _measure(client, account, "waist_cm", 86, local_date=yesterday)
    _measure(client, account, "neck_cm", 38)

    implausible = _measure(client, account, "waist_cm", 850)
    assert implausible.status_code == 422
    assert implausible.json()["error"]["code"] == "implausible_measurement"
    assert implausible.json()["error"]["message"].startswith(
        "Waist should be between 30 and 250 cm"
    )
    future = _measure(
        client, account, "neck_cm", 38, local_date=(date.today() + timedelta(days=5)).isoformat()
    )
    assert future.json()["error"]["code"] == "date_in_future"

    url = f"{V1}/profile/measurements"
    page1 = client.get(url, headers=account.headers, params={"limit": 2}).json()
    page2 = client.get(
        url, headers=account.headers, params={"limit": 2, "cursor": page1["next_cursor"]}
    ).json()
    seen = [(m["local_date"], m["metric"], m["value"]) for m in page1["items"] + page2["items"]]
    assert seen == [
        (TODAY, "neck_cm", 38.0),
        (TODAY, "waist_cm", 84.5),
        (yesterday, "waist_cm", 86.0),
    ]
    assert page2["next_cursor"] is None
    waist = client.get(url, headers=account.headers, params={"metric": "waist_cm"}).json()
    assert len(waist["items"]) == 2


def test_limitations_are_replaced_as_a_set(client: TestClient, account: Account) -> None:
    url = f"{V1}/profile/limitations"
    assert client.get(url, headers=account.headers).json() == {"active": []}
    client.put(url, headers=account.headers, json={"active": ["knee", "low_back"]})
    assert client.put(
        url, headers=account.headers, json={"active": ["shoulder", "knee"]}
    ).json() == {"active": ["knee", "shoulder"]}
    assert (
        client.put(url, headers=account.headers, json={"active": ["elbow", "spine"]}).status_code
        == 422
    )


def test_weigh_ins_one_per_day_idempotent_and_deletable(
    client: TestClient, account: Account
) -> None:
    url = f"{V1}/nutrition/weight-log"
    body = {"local_date": TODAY, "timezone": "Asia/Kolkata", "weight_kg": 80.4}
    first = client.post(url, headers=account.headers, json=body)
    again = client.post(url, headers=account.headers, json=body)  # a retry is harmless
    assert first.status_code == again.status_code == 201
    assert first.json() == again.json()
    assert first.json()["trend_weight_kg"] is None, (
        "no trend until M6; never a copy of the raw value"
    )

    client.post(url, headers=account.headers, json=body | {"weight_kg": 80.1})
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    client.post(
        url, headers=account.headers, json=body | {"local_date": yesterday, "weight_kg": 80.9}
    )
    items = client.get(url, headers=account.headers).json()["items"]
    assert [(i["local_date"], i["weight_kg"]) for i in items] == [(TODAY, 80.1), (yesterday, 80.9)]

    for bad in ({"weight_kg": 20}, {"weight_kg": 450}, {"timezone": "Nowhere/Land"}):
        assert client.post(url, headers=account.headers, json=body | bad).status_code == 422
    future = body | {"local_date": (date.today() + timedelta(days=3)).isoformat()}
    assert (
        client.post(url, headers=account.headers, json=future).json()["error"]["code"]
        == "date_in_future"
    )

    assert client.delete(f"{url}/{TODAY}", headers=account.headers).status_code == 204
    assert client.delete(f"{url}/{TODAY}", headers=account.headers).status_code == 404
    assert len(client.get(url, headers=account.headers).json()["items"]) == 1
