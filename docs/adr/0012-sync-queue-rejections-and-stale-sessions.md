# 0012 — What the queue does with refusals, and stale sessions

Status: accepted (M3) · Extends ADR 0003

## Context
ADR 0003 fixed the shape of the sync protocol. Building it raised four cases it did not settle: a change the server refuses, a phone that disappears mid-workout, starting a workout with no signal, and what a "delete" must remember.

## Decision
1. **Refusals do not block the queue.** The server answers each operation with `applied`, `duplicate`, `stale_ignored` or `rejected` (with a reason). A refusal never changes on retry (for example failure on a heavy barbell lift), so the phone records it, drops it, carries on, and tells the person "1 change was not accepted" with the reason. Network trouble, `5xx`, `429` and an expired sign-in are not refusals: the queue waits and retries with backoff and jitter.
2. **The queue has three kinds of entry:** `start`, a batch of set operations (at most 200, in order), and `complete`. They are always sent in the order they were made.
3. **Starting offline** uses the copy of today's day (and last performance) the phone saved when it was last online, valid only while its date is still today where the person is. The pending set rows are created on the phone from the prescription and sent as ordinary upserts, so "done" stays derived from sets on both sides.
4. **A delete is a tombstone** (`set_logs.deleted_at`) and carries the exercise it belonged to, so an older edit that arrives afterwards cannot bring the set back.
5. **A session untouched for 24 hours is `abandoned`** when the same user starts another. Otherwise a lost phone would block starting on a new one for ever. The `409 session_in_progress` still carries the existing session.
6. **Late set operations are accepted whatever the session's status**, so a workout finished offline (or abandoned in the meantime) still syncs in full. Pause and resume on a session that is already finished or abandoned answer `stale_ignored`: the finish wins.
7. **Last writer wins per set only.** Other operations (swap, reorder, flags, pause) are applied in the order they arrive. Two devices editing one session at once is not a supported case in V1.
8. **Operations are remembered for 30 days** (`client_operations`), then pruned by a daily job. A replay older than that is not protected.

## Consequences
- The simulator and the unit tests exercise the cases above; real airplane mode, and a second device, were not exercised.
- Pull sync of changes made on another device (`GET /sync/changes`) is moved to M9. A second device reads the live session from `GET /workouts/active`.
- Elapsed time is wall-clock since the last resume. If the app is closed mid-set and reopened later, that gap counts unless the person paused.
