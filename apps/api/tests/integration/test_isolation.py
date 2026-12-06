"""Rule 4: user A's data is never visible to, or changeable by, user B."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import API_PREFIX, app
from tests.integration.conftest import Account, onboard

V1 = "/api/v1"
TODAY = date.today().isoformat()

# Values that exist only in user A's data. None may appear in any response to user B.
A_WEIGHT, A_HEIGHT, A_WAIST = 93.7, 187.3, 101.3


@pytest.fixture
def populated(client: TestClient, account: Account) -> dict[str, str]:
    """User A with data in every M1 resource."""
    onboard(client, account, weight_kg=A_WEIGHT, height_cm=A_HEIGHT)
    h = account.headers
    client.put(
        f"{V1}/profile/measurements",
        headers=h,
        json={
            "local_date": TODAY,
            "timezone": "Asia/Kolkata",
            "metric": "waist_cm",
            "value": A_WAIST,
            "source": "measured",
        },
    )
    client.put(f"{V1}/profile/limitations", headers=h, json={"active": ["achilles"]})
    client.post(
        f"{V1}/profile/screening",
        headers=h,
        json={
            "kind": "special_situation",
            "questionnaire_version": "special-situations-1",
            "answers": [False, False, True, False, False],
        },
    )
    client.post(
        f"{V1}/users/me/consents",
        headers=h,
        json={"purpose": "analytics", "document_version": "draft-1", "granted": True},
    )
    client.get(f"{V1}/profile/assessment", headers=h)
    job = client.post(f"{V1}/users/me/export", headers=h).json()
    return {"export_job_id": job["job_id"]}


def _implemented_get_routes() -> list[str]:
    """Every parameterless GET that is built (does not answer 501), found from the contract."""
    paths = []
    for path, item in app.openapi()["paths"].items():
        if "get" in item and "{" not in path and path.startswith(API_PREFIX):
            paths.append(path)
    return sorted(paths)


def test_user_b_never_sees_user_a_data_on_any_built_route(
    client: TestClient, account: Account, other: Account, populated: dict[str, str]
) -> None:
    checked = 0
    for path in _implemented_get_routes():
        response = client.get(path, headers=other.headers)
        if response.status_code in (501, 422):  # later milestone, or needs query parameters
            continue
        checked += 1
        text = json.dumps(response.json())
        for secret in (
            account.email,
            str(A_WEIGHT),
            str(A_HEIGHT),
            str(A_WAIST),
            "achilles",
            "kidney_disease",
            "analytics",
        ):
            assert secret not in text, f"{path} leaked {secret!r} to another user"
    assert checked >= 8, "the matrix must cover the M1 routes"


def test_user_b_cannot_read_user_a_export_job(
    client: TestClient, other: Account, populated: dict[str, str]
) -> None:
    response = client.get(
        f"{V1}/users/me/export/{populated['export_job_id']}", headers=other.headers
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_user_b_writes_never_touch_user_a(
    client: TestClient, account: Account, other: Account, populated: dict[str, str]
) -> None:
    b = other.headers
    assert client.delete(f"{V1}/nutrition/weight-log/{TODAY}", headers=b).status_code == 404
    client.put(f"{V1}/profile/limitations", headers=b, json={"active": []})
    client.put(
        f"{V1}/profile/measurements",
        headers=b,
        json={
            "local_date": TODAY,
            "timezone": "Asia/Kolkata",
            "metric": "waist_cm",
            "value": 70,
            "source": "measured",
        },
    )
    client.post(
        f"{V1}/profile/screening",
        headers=b,
        json={
            "kind": "special_situation",
            "questionnaire_version": "special-situations-1",
            "answers": [False] * 5,
        },
    )
    client.delete(f"{V1}/users/me", headers=b)

    a = account.headers
    assert (
        client.get(f"{V1}/nutrition/weight-log", headers=a).json()["items"][0]["weight_kg"]
        == A_WEIGHT
    )
    assert client.get(f"{V1}/profile/limitations", headers=a).json() == {"active": ["achilles"]}
    assert (
        client.get(f"{V1}/profile/measurements", headers=a).json()["items"][0]["value"] == A_WAIST
    )
    assert client.get(f"{V1}/profile/screening", headers=a).json()[0]["outcome"] == "kidney_disease"
    assert client.get(f"{V1}/users/me", headers=a).json()["status"] == "active"


def test_a_client_supplied_id_cannot_overwrite_another_users_row(
    client: TestClient, account: Account, other: Account, populated: dict[str, str]
) -> None:
    a_row = client.get(f"{V1}/nutrition/weight-log", headers=account.headers).json()["items"][0]
    yesterday = date.fromordinal(date.today().toordinal() - 1).isoformat()
    response = client.post(
        f"{V1}/nutrition/weight-log",
        headers=other.headers,
        json={
            "id": a_row["id"],
            "local_date": yesterday,
            "timezone": "Asia/Kolkata",
            "weight_kg": 60,
        },
    )
    assert response.status_code == 409
    assert client.get(f"{V1}/nutrition/weight-log", headers=account.headers).json()["items"] == [
        a_row
    ]
