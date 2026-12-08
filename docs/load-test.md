# Load test (REL-1, NFR-2): laptop numbers

**These are laptop numbers, not a capacity claim.** API, Postgres and the load generator all ran on
one Apple M5 (10 cores), API with `uvicorn --workers 2`, no Redis (in-memory rate limiter), dev
database with seed data. Re-run on staging hardware before launch; that run is the one that counts.

Script: `apps/api/scripts/loadtest.py`. Each simulated person registers, onboards, starts a
workout, adds an exercise, then per round sends one set, searches foods ("rice") and pulls the
change feed. All people run at once, so concurrency equals `--users`.

    FORGE_RATE_LIMIT_REGISTER_MAX=100000 .venv/bin/uvicorn app.main:app --port 8001 --workers 2
    .venv/bin/python scripts/loadtest.py --base http://127.0.0.1:8001 --users 50 --rounds 20

It refuses a base URL that looks like production. It leaves `load-…@example.com` accounts
behind; delete them with `DELETE /api/v1/users/me` or drop the dev database.

## Results, 2026-12-07

NFR-2 target: p95 under 300 ms on everyday reads and writes. Run after password hashing moved
off the event loop (see below).

### 50 people at once, 20 rounds (6.2 s, 0 errors)

| Route | Calls | p50 ms | p95 ms | Max ms |
|---|---:|---:|---:|---:|
| register | 50 | 1553 | 1670 | 1677 |
| weigh-in | 50 | 92 | 392 | 394 |
| profile | 50 | 48 | 138 | 235 |
| exercises | 50 | 34 | 122 | 169 |
| workout start | 50 | 59 | 152 | 310 |
| set sync (`POST /workouts/sets`) | 1050 | 67 | 191 | 341 |
| food search | 1000 | 32 | 123 | 377 |
| sync pull (`GET /sync/changes`) | 1000 | 25 | 122 | 252 |

**Meets NFR-2** on the hot paths (set sync, food search, sync pull, start). Register is slow by
design: password hashing is deliberately expensive, and register is rate limited per IP. The
first weigh-in recomputes the trend and targets, once per person.

### 200 people at once, 10 rounds (14.9 s, 0 errors)

| Route | Calls | p50 ms | p95 ms | Max ms |
|---|---:|---:|---:|---:|
| register | 200 | 1624 | 3656 | 5885 |
| set sync | 2200 | 288 | 975 | 2274 |
| food search | 2000 | 211 | 873 | 1992 |
| sync pull | 2000 | 155 | 865 | 2513 |

**Fails NFR-2** at this concurrency: 200 password hashes plus the load generator saturate the
laptop's CPU, and every route queues. No errors and no lost writes.

## Changes made because of this test

- Password hashing and checking (register, login, password change) now run in a thread
  (`asyncio.to_thread`) instead of on the event loop, so one sign-up no longer pauses every other
  request on that worker. Before the change, 200 people gave register p95 5513 ms and set sync
  p95 913 ms; after, 3656 ms and 975 ms. The hot paths barely moved because the machine, not
  the loop, was the limit.

## What this means for launch

- 200 people in the same second is far beyond a beta. Scale with more workers or instances;
  the sync and search queries are not the bottleneck.
- Re-run on staging with Redis, a separate database host and the production worker count.
