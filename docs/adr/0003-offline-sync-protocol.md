# 0003 — Offline sync protocol

Status: accepted, built in M3 (changes recorded in ADR 0012) · Build plan §5.2

## Context
A gym often has no signal. Losing or duplicating a logged set is the worst failure the product can have in V1.

## Decision
**Local-first with an outbox.**

1. On the phone, SQLite (expo-sqlite) is the source of truth during a workout. Every change is written locally first, then appended to an `outbox` table in the same transaction.
2. A sync worker drains the outbox in order to `POST /api/v1/workouts/sets` as a batch of operations. Each operation has a `client_op_id` (UUID), an `op_type`, the target resource ID and `client_updated_at`.
3. The server records each processed operation in `client_operations` (unique on `user_id, client_op_id`) with its result. A duplicate answers `duplicate` and changes nothing.
4. **Conflict rule:** per set, last writer wins on `client_updated_at`; server receive time breaks ties. An operation older than the stored row is acknowledged and ignored, so out-of-order delivery converges.
5. The server never recomputes values the user entered. It recomputes derived data only (volume, e1RM, PRs, derived exercise completion).
6. One active session per user, enforced by a partial unique index. A second device gets `409` with the existing session.
7. Retries use exponential backoff with jitter. The outbox survives app kill and reboot because it lives in SQLite.
8. The same mechanism carries food logs, weight logs and recovery logs (M6 onwards; M3 carries workouts only).

## Why not CRDTs or a sync engine
One user edits their own data, almost always from one device. Per-row last-writer-wins with idempotent operations is enough and is easy to test. A general sync engine would add a dependency on the most critical path.

## Consequences
- Device clocks can be wrong. `client_updated_at` is only compared between writes to the same set by the same user; the server stores its own receive time for audit.
- Exit criteria in M3 are automated: kill mid-workout, whole workout in airplane mode, duplicate delivery, reordered delivery.
