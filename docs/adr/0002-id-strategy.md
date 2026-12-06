# 0002 — ID strategy

Status: proposed (M0) · Build plan §4

## Context
Workout sessions, exercise sessions, set logs and food logs are created on the phone, often offline. The client must be able to name a record before the server has seen it, and a retried write must not create a second record (rule 5).

## Decision
- Every primary key is a `uuid`. New IDs are **UUIDv7** (time-ordered, so B-tree indexes stay compact and rows sort roughly by creation).
- For offline-writable resources (`workout_sessions`, `exercise_sessions`, `set_logs`, `food_logs`, `weight_logs`, `recovery_logs`) the **client generates the ID**. The server accepts it if it is a valid UUID and not already owned by another user.
- Server-only resources get their ID from the server (`uuid7()` in Python; PostgreSQL's native `uuidv7()` where the server version provides it).
- No auto-increment integers anywhere, including join tables that need a surrogate key.
- IDs are never used as authorisation. Knowing an ID grants nothing; `get_owned_or_404` returns 404 for another user's row so existence is not leaked.

## Consequences
- A client could send a UUIDv4; that is accepted. Ordering by ID is a convenience, not a guarantee, so queries order by explicit timestamps.
- An ID collision with another user's row returns 404/409 to the sender and is logged as a security event.
