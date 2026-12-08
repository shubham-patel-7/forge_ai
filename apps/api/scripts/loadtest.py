"""Load test for sync and search (REL-1, NFR-2). Local or staging only; never production.

Each simulated person registers, onboards, starts a workout and adds an exercise, then for
`--rounds` rounds sends one set, searches foods and pulls the change feed, all concurrently.
Prints p50 / p95 / max per route and the error count. NFR-2 asks for p95 under 300 ms on reads.

    FORGE_RATE_LIMIT_REGISTER_MAX=100000 uv run uvicorn app.main:app --port 8001 --workers 2
    uv run python scripts/loadtest.py --base http://127.0.0.1:8001 --users 50 --rounds 20
"""

import argparse
import asyncio
import statistics
import time
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Any

import httpx2 as httpx

V1 = "/api/v1"
TZ = "Asia/Kolkata"
TODAY = date.today().isoformat()
PROFILE = {
    "date_of_birth": date(date.today().year - 30, 1, 1).isoformat(), "sex_for_equations": "female",
    "height_cm": 165, "experience_level": "beginner", "training_age_months": 0,
    "activity_level": "moderate", "primary_goal": "maintenance", "diet_type": "vegetarian",
    "training_days_per_week": 3, "session_duration_min": 60, "region": "IN", "timezone": TZ,
}  # fmt: skip
CONSENTS = [
    {"purpose": "terms", "document_version": "draft-1", "granted": True},
    {"purpose": "health_data", "document_version": "draft-1", "granted": True},
]

timings: dict[str, list[float]] = defaultdict(list)
errors: dict[str, int] = defaultdict(int)


async def call(client: httpx.AsyncClient, name: str, method: str, url: str, **kw: Any) -> Any:
    started = time.perf_counter()
    response = await client.request(method, url, **kw)
    timings[name].append((time.perf_counter() - started) * 1000)
    if response.status_code >= 400:
        errors[name] += 1
        raise RuntimeError(f"{name}: {response.status_code} {response.text[:200]}")
    return response.json() if response.content else None


async def person(base: str, rounds: int) -> None:
    async with httpx.AsyncClient(base_url=base, timeout=30) as client:
        email = f"load-{uuid.uuid4().hex[:12]}@example.com"
        body = {"email": email, "password": "load test password 123", "consents": CONSENTS,
                "date_of_birth": PROFILE["date_of_birth"], "timezone": TZ}  # fmt: skip
        tokens = await call(client, "register", "POST", f"{V1}/auth/register", json=body)
        client.headers["Authorization"] = f"Bearer {tokens['access_token']}"
        weigh = {"local_date": TODAY, "timezone": TZ, "weight_kg": 62}
        await call(client, "weigh_in", "POST", f"{V1}/nutrition/weight-log", json=weigh)
        await call(client, "profile", "PUT", f"{V1}/profile", json=PROFILE)
        found = await call(client, "exercises", "GET", f"{V1}/exercises", params={"q": "squat"})
        lifts = [e["id"] for e in found["items"] if e["logging_modality"] == "load_reps"]
        workout = str(uuid.uuid4())
        start = {"id": workout, "local_date": TODAY, "timezone": TZ, "exercise_session_ids": [],
                 "started_at": datetime.now(UTC).isoformat()}  # fmt: skip
        await call(client, "workout_start", "POST", f"{V1}/workouts/start", json=start)
        slot = str(uuid.uuid4())
        add = {"op": "add_exercise", "client_op_id": str(uuid.uuid4()), "exercise_session_id": slot,
               "client_updated_at": datetime.now(UTC).isoformat(),
               "workout_session_id": workout, "exercise_id": lifts[0], "position": 0}  # fmt: skip
        await call(client, "sync_ops", "POST", f"{V1}/workouts/sets", json={"operations": [add]})
        cursor = None
        for i in range(rounds):
            now = datetime.now(UTC).isoformat()
            item = {"id": str(uuid.uuid4()), "exercise_session_id": slot, "set_index": i,
                    "set_type": "working", "status": "completed", "reps": 8, "load_kg": 40,
                    "client_updated_at": now}  # fmt: skip
            op = {"op": "upsert_set", "client_op_id": str(uuid.uuid4()),
                  "client_updated_at": now, "set": item}  # fmt: skip
            await call(client, "sync_ops", "POST", f"{V1}/workouts/sets", json={"operations": [op]})
            await call(client, "food_search", "GET", f"{V1}/foods/search", params={"q": "rice"})
            params: dict[str, str] = {"cursor": cursor} if cursor else {}
            feed = await call(client, "sync_pull", "GET", f"{V1}/sync/changes", params=params)
            cursor = feed["next_cursor"]


def p(values: list[float], q: int) -> float:
    if len(values) < 2:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[q - 1]


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://127.0.0.1:8001")
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument("--rounds", type=int, default=10)
    args = parser.parse_args()
    if any(host in args.base for host in ("forge.ai", "prod")):
        raise SystemExit("Refusing to load-test what looks like production.")
    started = time.perf_counter()
    results = await asyncio.gather(
        *(person(args.base, args.rounds) for _ in range(args.users)), return_exceptions=True
    )
    elapsed = time.perf_counter() - started
    failed = [r for r in results if isinstance(r, BaseException)]
    print(f"{args.users} people x {args.rounds} rounds in {elapsed:.1f} s; {len(failed)} failed")
    for error in failed[:3]:
        print("  ", error)
    print(f"{'route':<15}{'calls':>7}{'p50 ms':>9}{'p95 ms':>9}{'max ms':>9}{'errors':>8}")
    for name, values in timings.items():
        print(f"{name:<15}{len(values):>7}{p(values, 50):>9.0f}{p(values, 95):>9.0f}"
              f"{max(values):>9.0f}{errors[name]:>8}")  # fmt: skip
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
