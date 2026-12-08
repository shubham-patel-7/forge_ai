import json
import urllib.error
import urllib.request
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AuditLog, User
from app.workers import export
from app.workers.tasks import purge_deleted_accounts
from tests.integration.conftest import PASSWORD, Account, onboard, register, register_payload

V1 = "/api/v1"


def _download(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=10) as response:
        document: dict[str, Any] = json.loads(response.read())
    return document


def test_every_user_owned_table_is_in_the_export() -> None:
    assert export.owned_tables() == [
        "account_jobs", "assessment_snapshots", "audit_logs", "body_measurements",
        "calorie_target_history", "client_operations", "coach_conversations", "coach_messages",
        "consents", "diet_plans", "exercise_favourites", "exercise_sessions", "food_logs",
        "habit_logs", "habit_targets", "maintenance_estimates", "nutrition_days",
        "nutrition_goals", "pending_actions", "personal_records", "progression_history",
        "recipes", "recommendation_audit_logs", "recovery_logs", "refresh_tokens",
        "safety_screenings",
        "saved_meals", "set_logs", "sync_changes", "training_programs", "user_equipment", "user_equipment_state",
        "user_limitations", "user_preferences", "user_profiles", "weight_logs", "workout_sessions",
    ]  # fmt: skip


def test_export_contains_the_users_data_and_nobody_elses(
    client: TestClient, account: Account, other: Account
) -> None:
    onboard(client, account, weight_kg=91.3)
    onboard(client, other, weight_kg=67.9)

    started = client.post(f"{V1}/users/me/export", headers=account.headers)
    assert started.status_code == 202
    job = started.json()
    assert job["status"] == "done", "jobs run inline in tests"
    status = client.get(f"{V1}/users/me/export/{job['job_id']}", headers=account.headers).json()
    assert status["download_url"].startswith("http")

    document = _download(status["download_url"])
    raw = json.dumps(document)
    assert document["account"][0]["email"] == account.email
    assert [w["weight_kg"] for w in document["tables"]["weight_logs"]] == [91.3]
    assert document["tables"]["user_profiles"][0]["height_cm"] == 175.0
    assert {c["purpose"] for c in document["tables"]["consents"]} == {"terms", "health_data"}
    expected = set(export.owned_tables()) | {"exercises", "food_items"}
    expected |= {t for t, _, _ in export.CHILD_TABLES}
    assert set(document["tables"]) == expected

    assert other.email not in raw and "67.9" not in raw
    assert "password_hash" not in raw and "token_hash" not in raw and "argon2" not in raw
    assert account.refresh_token not in raw


def test_export_link_is_signed_and_short_lived(client: TestClient, account: Account) -> None:
    job = client.post(f"{V1}/users/me/export", headers=account.headers).json()
    url = job["download_url"]
    assert "X-Amz-Signature=" in url
    assert f"X-Amz-Expires={get_settings().export_url_ttl_s}" in url
    unsigned = url.split("?")[0]
    try:
        urllib.request.urlopen(unsigned, timeout=10)
    except urllib.error.HTTPError as error:
        assert error.code == 403
    else:
        raise AssertionError("the export must not be readable without the signature")


def test_delete_locks_out_at_once_and_purges_after_the_grace_period(
    client: TestClient, db: Session
) -> None:
    account = register(client)
    onboard(client, account)
    client.post(f"{V1}/users/me/export", headers=account.headers)

    response = client.delete(f"{V1}/users/me", headers=account.headers)
    assert response.status_code == 202
    assert response.json()["status"] == "queued"

    # Locked out immediately, on every path.
    assert client.get(f"{V1}/users/me", headers=account.headers).status_code == 401
    assert (
        client.post(f"{V1}/auth/refresh", json={"refresh_token": account.refresh_token}).status_code
        == 401
    )
    login = client.post(f"{V1}/auth/login", json={"email": account.email, "password": PASSWORD})
    assert login.status_code == 401

    user_id = db.execute(select(User.id).where(User.email == account.email)).scalar_one()
    grace = get_settings().account_deletion_grace_days

    def weigh_ins() -> int:
        db.rollback()
        count: int = db.execute(
            text("select count(*) from weight_logs where user_id = :u"), {"u": user_id}
        ).scalar_one()
        return count

    # Inside the grace period the data is still there.
    early = datetime.now(UTC) + timedelta(days=grace - 1)
    purge_deleted_accounts(early.isoformat())
    assert weigh_ins() == 1

    late = datetime.now(UTC) + timedelta(days=grace + 1)
    assert purge_deleted_accounts(late.isoformat()) >= 1
    assert weigh_ins() == 0
    for table in export.owned_tables():
        if table == "audit_logs":
            continue
        remaining = db.execute(
            text(f"select count(*) from {table} where user_id = :u"), {"u": user_id}
        )
        assert remaining.scalar_one() == 0, f"{table} still holds rows after the purge"
    assert db.execute(select(User).where(User.id == user_id)).first() is None

    # The audit trail survives without pointing at the person.
    assert db.execute(select(AuditLog).where(AuditLog.user_id == user_id)).first() is None
    assert (
        db.execute(select(AuditLog).where(AuditLog.action == "account.purged")).first() is not None
    )


def test_the_email_can_be_registered_again_after_deletion(client: TestClient) -> None:
    account = register(client)
    client.delete(f"{V1}/users/me", headers=account.headers)
    again = client.post(f"{V1}/auth/register", json=register_payload(account.email))
    assert again.status_code == 201
    headers = {"Authorization": f"Bearer {again.json()['access_token']}"}
    fresh = client.get(f"{V1}/profile/assessment", headers=headers).json()
    assert fresh["bmi"] is None, "the new account starts empty"


def test_export_document_shape() -> None:
    document = {"when": datetime(2026, 1, 2, tzinfo=UTC), "day": date(2026, 1, 2)}
    assert json.loads(export.to_json(document)) == {
        "day": "2026-01-02",
        "when": "2026-01-02T00:00:00+00:00",
    }
