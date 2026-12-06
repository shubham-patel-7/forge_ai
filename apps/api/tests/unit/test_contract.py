"""Structural checks on the API contract. These guard rule 4 before any feature exists."""

import json
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import API_PREFIX, PUBLIC_PATHS, app

REPO_ROOT = Path(__file__).resolve().parents[4]
METHODS = {"get", "post", "put", "patch", "delete"}

# The OpenAPI document is the contract, so the checks read it rather than FastAPI internals.
SPEC: dict[str, Any] = app.openapi()
OPERATIONS: list[tuple[str, str, dict[str, Any]]] = [
    (method.upper(), path, op)
    for path, item in SPEC["paths"].items()
    for method, op in item.items()
    if method in METHODS
]
PROTECTED = [(m, p) for m, p, _ in OPERATIONS if p not in PUBLIC_PATHS]

# Endpoints the build plan requires (spec §20 as quoted in the plan, plus §1 #11 additions).
REQUIRED = {
    ("POST", "/auth/register"),
    ("POST", "/auth/login"),
    ("POST", "/auth/refresh"),
    ("POST", "/auth/logout"),
    ("GET", "/users/me"),
    ("PATCH", "/users/me"),
    ("DELETE", "/users/me"),
    ("POST", "/users/me/export"),
    ("GET", "/profile/assessment"),
    ("POST", "/programs/generate"),
    ("GET", "/workouts/today"),
    ("POST", "/workouts/start"),
    ("POST", "/workouts/sets"),
    ("POST", "/workouts/{session_id}/complete"),
    ("GET", "/workouts/history"),
    ("PUT", "/equipment/profile"),
    ("POST", "/exercises/alternatives"),
    ("GET", "/analytics/strength"),
    ("GET", "/analytics/volume"),
    ("POST", "/nutrition/calculate"),
    ("GET", "/nutrition/maintenance"),
    ("POST", "/nutrition/goals"),
    ("GET", "/nutrition/macros"),
    ("POST", "/nutrition/weight-log"),
    ("POST", "/nutrition/food-log"),
    ("GET", "/foods/search"),
    ("POST", "/recipes"),
    ("PUT", "/recovery/logs/{local_date}"),
    ("POST", "/coach/chat"),
    ("POST", "/coach/analyze"),
    ("GET", "/coach/recommendations"),
    ("GET", "/sync/changes"),
}


def _fill(path: str) -> str:
    out = path
    for name in ("local_date",):
        out = out.replace("{" + name + "}", "2026-01-01")
    while "{" in out:
        start, end = out.index("{"), out.index("}")
        out = out[:start] + str(uuid.uuid4()) + out[end + 1 :]
    return out


def test_required_endpoints_are_declared() -> None:
    declared = {(method, path.removeprefix(API_PREFIX)) for method, path, _ in OPERATIONS}
    assert REQUIRED - declared == set()


def test_everything_is_versioned_except_health() -> None:
    assert [p for _, p, _ in OPERATIONS if not p.startswith(API_PREFIX)] == ["/health"]


def test_operation_ids_are_unique() -> None:
    ids = [op["operationId"] for _, _, op in OPERATIONS]
    assert len(ids) == len(set(ids))


def test_there_are_protected_routes_to_check() -> None:
    assert len(PROTECTED) > 80


@pytest.mark.parametrize(("method", "path"), PROTECTED, ids=lambda v: str(v))
def test_protected_routes_reject_anonymous_callers(
    method: str, path: str, client: TestClient
) -> None:
    response = client.request(method, _fill(path))
    assert response.status_code == 401, f"{method} {path} is reachable without a token"
    assert response.json()["error"]["code"] == "unauthenticated"


def test_protected_routes_declare_security_in_the_contract() -> None:
    missing = [
        f"{m} {p}" for m, p, op in OPERATIONS if p not in PUBLIC_PATHS and not op.get("security")
    ]
    assert missing == []


def test_public_routes_are_exactly_the_allowlist() -> None:
    open_paths = {p for _, p, op in OPERATIONS if not op.get("security")}
    assert open_paths == set(PUBLIC_PATHS)


def test_every_success_response_is_typed() -> None:
    untyped = []
    for method, path, op in OPERATIONS:
        for status, response in op["responses"].items():
            if status.startswith("2") and status != "204" and "content" not in response:
                untyped.append(f"{method} {path} {status}")
    assert untyped == []


def test_committed_openapi_matches_the_app() -> None:
    """`make openapi` must be re-run whenever the contract changes."""
    committed = REPO_ROOT / "docs" / "openapi.json"
    assert committed.exists(), "run `make openapi`"
    assert json.loads(committed.read_text()) == SPEC
