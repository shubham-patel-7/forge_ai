"""Integration tests run against real PostgreSQL, Redis and S3-compatible storage.

Start them with `make infra-local` (or `make infra` with Docker). The database is rebuilt
from empty by the migrations at the start of every run, so a broken migration fails here.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

import pytest
import redis
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.db.session import get_sync_engine, sync_session
from app.seed.__main__ import load_foods
from app.seed.__main__ import run as load_catalogue

PASSWORD = "correct horse battery staple"
CONSENTS = [
    {"purpose": "terms", "document_version": "draft-1", "granted": True},
    {"purpose": "health_data", "document_version": "draft-1", "granted": True},
]


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    settings = get_settings()
    assert settings.environment == "test"
    with get_sync_engine().begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")
    with sync_session() as session:
        load_catalogue(session)
        load_foods(session)
    redis.Redis.from_url(settings.redis_url).flushdb()


@pytest.fixture
def db() -> Iterator[Session]:
    with sync_session() as session:
        yield session


@dataclass
class Account:
    email: str
    password: str
    access_token: str
    refresh_token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


def adult_birth_date(age: int = 25) -> str:
    """1 January, so the age is exact on any day the tests run."""
    return date(date.today().year - age, 1, 1).isoformat()


def register_payload(email: str | None = None, **over: Any) -> dict[str, Any]:
    return {
        "email": email or f"user-{uuid.uuid4().hex[:12]}@example.com",
        "password": PASSWORD,
        "date_of_birth": adult_birth_date(),
        "timezone": "Asia/Kolkata",
        "consents": CONSENTS,
    } | over


def register(client: TestClient, **over: Any) -> Account:
    payload = register_payload(**over)
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    return Account(
        payload["email"], payload["password"], body["access_token"], body["refresh_token"]
    )


PROFILE = {
    "date_of_birth": adult_birth_date(),
    "sex_for_equations": "male",
    "height_cm": 175,
    "experience_level": "beginner",
    "training_age_months": 0,
    "activity_level": "moderate",
    "primary_goal": "maintenance",
    "diet_type": "vegetarian",
    "training_days_per_week": 3,
    "session_duration_min": 60,
    "region": "IN",
    "timezone": "Asia/Kolkata",
}


def onboard(client: TestClient, account: Account, *, weight_kg: float = 80, **profile: Any) -> None:
    """The science spec §9 reference person unless overridden: 80 kg, 175 cm, 25 y, male."""
    response = client.post(
        "/api/v1/nutrition/weight-log",
        headers=account.headers,
        json={
            "local_date": date.today().isoformat(),
            "timezone": "Asia/Kolkata",
            "weight_kg": weight_kg,
        },
    )
    assert response.status_code == 201, response.text
    response = client.put("/api/v1/profile", headers=account.headers, json=PROFILE | profile)
    assert response.status_code == 200, response.text


@pytest.fixture
def account(client: TestClient) -> Account:
    return register(client)


@pytest.fixture
def other(client: TestClient) -> Account:
    return register(client)
