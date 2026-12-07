import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AuditLog, RefreshToken, User
from tests.integration.conftest import PASSWORD, Account, register, register_payload

V1 = "/api/v1"


def _code(response: Response) -> str:
    return str(response.json()["error"]["code"])


# --- Registration ----------------------------------------------------------------------


def test_register_then_read_own_account(client: TestClient, account: Account, db: Session) -> None:
    me = client.get(f"{V1}/users/me", headers=account.headers)
    assert me.status_code == 200
    assert me.json()["email"] == account.email
    assert me.json()["status"] == "active"
    assert me.json()["email_verified"] is False

    stored = db.execute(select(User).where(User.email == account.email)).scalar_one()
    assert stored.password_hash.startswith("$argon2id$")
    assert PASSWORD not in stored.password_hash


def test_under_18_is_refused_and_nothing_is_stored(client: TestClient, db: Session) -> None:
    today = date.today()
    seventeen = date(today.year - 17, 1, 1).isoformat()
    payload = register_payload(date_of_birth=seventeen)
    response = client.post(f"{V1}/auth/register", json=payload)
    assert response.status_code == 403
    assert _code(response) == "age_restricted"
    assert "18" in response.json()["error"]["message"]
    assert db.execute(select(User).where(User.email == payload["email"])).first() is None


@pytest.mark.parametrize("drop", ["terms", "health_data"])
def test_required_consents(client: TestClient, drop: str) -> None:
    consents = [c for c in register_payload()["consents"] if c["purpose"] != drop]
    response = client.post(f"{V1}/auth/register", json=register_payload(consents=consents))
    assert response.status_code == 422
    assert _code(response) == "consent_required"
    assert response.json()["error"]["details"]["missing"] == [drop]


def test_consent_must_name_the_current_document_version(client: TestClient) -> None:
    consents = [
        {"purpose": "terms", "document_version": "v0", "granted": True},
        {"purpose": "health_data", "document_version": "draft-1", "granted": True},
    ]
    response = client.post(f"{V1}/auth/register", json=register_payload(consents=consents))
    assert response.status_code == 422
    assert _code(response) == "consent_version_mismatch"


def test_email_is_unique_ignoring_case(client: TestClient, account: Account) -> None:
    response = client.post(f"{V1}/auth/register", json=register_payload(account.email.upper()))
    assert response.status_code == 409
    assert _code(response) == "email_taken"


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("email", "not-an-email", "invalid_email"),
        ("timezone", "Mars/Olympus", "invalid_timezone"),
        ("password", "short", "validation_error"),
    ],
)
def test_bad_registration_input(client: TestClient, field: str, value: str, code: str) -> None:
    response = client.post(f"{V1}/auth/register", json=register_payload(**{field: value}))
    assert response.status_code == 422
    assert _code(response) == code


# --- Sign in ---------------------------------------------------------------------------


def test_login_and_wrong_password_look_the_same_as_unknown_email(
    client: TestClient, account: Account
) -> None:
    ok = client.post(f"{V1}/auth/login", json={"email": account.email, "password": PASSWORD})
    assert ok.status_code == 200
    assert ok.json()["token_type"] == "bearer"
    assert ok.json()["expires_in"] == get_settings().access_token_ttl_s

    wrong = client.post(
        f"{V1}/auth/login", json={"email": account.email, "password": "nope-nope-nope"}
    )
    unknown = client.post(
        f"{V1}/auth/login", json={"email": f"{uuid.uuid4().hex}@example.com", "password": PASSWORD}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["code"] == unknown.json()["error"]["code"] == "invalid_credentials"
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


def test_login_is_rate_limited(
    client: TestClient, account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_login_max", 3)
    body = {"email": account.email, "password": "wrong-wrong-wrong"}
    codes = [client.post(f"{V1}/auth/login", json=body).status_code for _ in range(5)]
    assert codes == [401, 401, 401, 429, 429]
    blocked = client.post(f"{V1}/auth/login", json={"email": account.email, "password": PASSWORD})
    assert blocked.status_code == 429, "the right password does not bypass the limit"
    assert blocked.json()["error"]["details"]["retry_after_s"] > 0


# --- Refresh-token rotation ------------------------------------------------------------


def test_refresh_rotates_and_the_old_token_stops_working(
    client: TestClient, account: Account, db: Session
) -> None:
    first = client.post(f"{V1}/auth/refresh", json={"refresh_token": account.refresh_token})
    assert first.status_code == 200
    rotated = first.json()
    assert rotated["refresh_token"] != account.refresh_token
    headers = {"Authorization": f"Bearer {rotated['access_token']}"}
    assert client.get(f"{V1}/users/me", headers=headers).status_code == 200

    # Only hashes are stored, and the old row points at its replacement.
    rows = db.execute(select(RefreshToken).order_by(RefreshToken.created_at)).scalars().all()
    mine = [r for r in rows if r.replaced_by_id is not None or r.revoked_at is None]
    assert all(account.refresh_token not in r.token_hash for r in mine)


def test_replaying_a_rotated_token_revokes_the_whole_family(
    client: TestClient, account: Account, db: Session
) -> None:
    rotated = client.post(
        f"{V1}/auth/refresh", json={"refresh_token": account.refresh_token}
    ).json()

    replay = client.post(f"{V1}/auth/refresh", json={"refresh_token": account.refresh_token})
    assert replay.status_code == 401
    assert _code(replay) == "refresh_token_reused"

    # The legitimate holder is signed out too: neither copy keeps a session.
    again = client.post(f"{V1}/auth/refresh", json={"refresh_token": rotated["refresh_token"]})
    assert again.status_code == 401
    headers = {"Authorization": f"Bearer {rotated['access_token']}"}
    assert client.get(f"{V1}/users/me", headers=headers).status_code == 401

    actions = db.execute(select(AuditLog.action).where(AuditLog.action == "refresh.reuse_detected"))
    assert actions.first() is not None


def test_unknown_refresh_token(client: TestClient) -> None:
    response = client.post(f"{V1}/auth/refresh", json={"refresh_token": "made-up"})
    assert response.status_code == 401
    assert _code(response) == "invalid_refresh_token"


def test_logout_ends_the_session_at_once(client: TestClient, account: Account) -> None:
    assert client.post(f"{V1}/auth/logout", headers=account.headers).status_code == 204
    assert client.get(f"{V1}/users/me", headers=account.headers).status_code == 401
    refresh = client.post(f"{V1}/auth/refresh", json={"refresh_token": account.refresh_token})
    assert refresh.status_code == 401


def test_logout_leaves_other_devices_signed_in(client: TestClient, account: Account) -> None:
    second = client.post(
        f"{V1}/auth/login",
        json={"email": account.email, "password": PASSWORD, "device_label": "iPad"},
    ).json()
    client.post(f"{V1}/auth/logout", headers=account.headers)
    headers = {"Authorization": f"Bearer {second['access_token']}"}
    assert client.get(f"{V1}/users/me", headers=headers).status_code == 200


def test_tampered_or_foreign_tokens_are_rejected(client: TestClient, account: Account) -> None:
    for token in (account.access_token[:-2] + "xx", "garbage", account.refresh_token):
        response = client.get(f"{V1}/users/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert _code(response) == "invalid_token"


# --- Account changes -------------------------------------------------------------------


def test_password_change_needs_the_current_password_and_signs_out_other_devices(
    client: TestClient, account: Account
) -> None:
    other_device = client.post(
        f"{V1}/auth/login", json={"email": account.email, "password": PASSWORD}
    ).json()
    new_password = "a brand new passphrase"

    refused = client.patch(
        f"{V1}/users/me",
        headers=account.headers,
        json={"current_password": "wrong-wrong-wrong", "new_password": new_password},
    )
    assert refused.status_code == 403
    assert _code(refused) == "password_required"

    changed = client.patch(
        f"{V1}/users/me",
        headers=account.headers,
        json={"current_password": PASSWORD, "new_password": new_password},
    )
    assert changed.status_code == 200
    assert client.get(f"{V1}/users/me", headers=account.headers).status_code == 200
    stale = {"Authorization": f"Bearer {other_device['access_token']}"}
    assert client.get(f"{V1}/users/me", headers=stale).status_code == 401

    old = client.post(f"{V1}/auth/login", json={"email": account.email, "password": PASSWORD})
    new = client.post(f"{V1}/auth/login", json={"email": account.email, "password": new_password})
    assert (old.status_code, new.status_code) == (401, 200)


def test_email_change_cannot_take_someone_elses_address(
    client: TestClient, account: Account, other: Account
) -> None:
    taken = client.patch(
        f"{V1}/users/me",
        headers=account.headers,
        json={"current_password": PASSWORD, "email": other.email},
    )
    assert taken.status_code == 409
    fresh = f"renamed-{uuid.uuid4().hex[:10]}@example.com"
    ok = client.patch(
        f"{V1}/users/me",
        headers=account.headers,
        json={"current_password": PASSWORD, "email": fresh},
    )
    assert ok.status_code == 200 and ok.json()["email"] == fresh


# --- Preferences and consents ----------------------------------------------------------


def test_preferences_round_trip(client: TestClient, account: Account) -> None:
    defaults = client.get(f"{V1}/users/me/preferences", headers=account.headers).json()
    assert defaults["unit_system"] == "metric"
    assert defaults["bmr_equation"] == "mifflin_st_jeor"
    assert defaults["exercise_calories_added"] is False

    updated = client.put(
        f"{V1}/users/me/preferences",
        headers=account.headers,
        json=defaults | {"unit_system": "imperial", "bmi_cutoff_set": "india"},
    )
    assert updated.status_code == 200
    again = client.get(f"{V1}/users/me/preferences", headers=account.headers).json()
    assert (again["unit_system"], again["bmi_cutoff_set"]) == ("imperial", "india")


def test_exercise_calories_can_never_be_switched_on(client: TestClient, account: Account) -> None:
    response = client.put(
        f"{V1}/users/me/preferences",
        headers=account.headers,
        json={"exercise_calories_added": True},
    )
    assert response.status_code == 422


def test_consents_are_append_only_and_the_newest_wins(
    client: TestClient, account: Account, db: Session
) -> None:
    url = f"{V1}/users/me/consents"
    for granted in (True, False):
        response = client.post(
            url,
            headers=account.headers,
            json={"purpose": "marketing", "document_version": "draft-1", "granted": granted},
        )
        assert response.status_code == 201
    current = {c["purpose"]: c["granted"] for c in client.get(url, headers=account.headers).json()}
    assert current == {"terms": True, "health_data": True, "marketing": False}

    history = db.execute(
        text(
            "select count(*) from consents c join users u on u.id = c.user_id "
            "where u.email = :email and c.purpose = 'marketing'"
        ),
        {"email": account.email},
    ).scalar_one()
    assert history == 2, "withdrawal adds a row; it never rewrites history"


def test_a_required_consent_cannot_be_withdrawn_in_place(
    client: TestClient, account: Account
) -> None:
    response = client.post(
        f"{V1}/users/me/consents",
        headers=account.headers,
        json={"purpose": "health_data", "document_version": "draft-1", "granted": False},
    )
    assert response.status_code == 409
    assert "delete your account" in response.json()["error"]["message"]


# --- Audit and placeholders ------------------------------------------------------------


def test_audit_trail_has_no_health_data(client: TestClient, db: Session) -> None:
    account = register(client)
    client.post(
        f"{V1}/profile/screening",
        headers=account.headers,
        json={"kind": "scoff", "questionnaire_version": "scoff-style-1", "answers": [True] * 5},
    )
    rows = (
        db.execute(
            select(AuditLog)
            .join(User, User.id == AuditLog.user_id)
            .where(User.email == account.email)
        )
        .scalars()
        .all()
    )
    assert {r.action for r in rows} >= {"account.registered", "screening.submitted"}
    for row in rows:
        assert set(row.meta) <= {"device_label", "reason", "purpose", "granted", "kind", "fields"}
        assert "ed_positive" not in str(row.meta), "the outcome of a screen is never audited"


def test_routes_from_later_milestones_still_answer_501(
    client: TestClient, account: Account
) -> None:
    response = client.get(f"{V1}/coach/recommendations", headers=account.headers)
    assert response.status_code == 501
    assert response.json()["error"]["details"]["milestone"] == "M8"
