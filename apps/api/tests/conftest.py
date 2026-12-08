"""Test settings are fixed here, before the app is imported, so a test run can never
touch a development or production database."""

import os
from collections.abc import Iterator

# CI provides its own database URL; everything else defaults to the local test services.
os.environ.setdefault(
    "FORGE_DATABASE_URL", "postgresql+psycopg://forge:forge@localhost:5432/forge_test"
)
os.environ["FORGE_ENVIRONMENT"] = "test"
os.environ["FORGE_OPEN_FOOD_FACTS_ENABLED"] = "false"
os.environ["FORGE_REDIS_URL"] = os.environ.get("FORGE_TEST_REDIS_URL", "redis://localhost:6379/15")
os.environ["FORGE_S3_BUCKET"] = "forge-test"
os.environ["FORGE_CELERY_EAGER"] = "true"
# Limits are raised so unrelated tests do not trip them; test_rate_limit lowers them again.
for _name in ("REGISTER", "LOGIN", "REFRESH"):
    os.environ[f"FORGE_RATE_LIMIT_{_name}_MAX"] = "1000000"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    # One client for the whole run: the async database and Redis pools belong to its loop.
    with TestClient(app) as test_client:
        yield test_client
