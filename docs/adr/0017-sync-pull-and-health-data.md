# 0017 — Sync pull and imported health data

Status: accepted (M9) · Build plan §6 · SRS SYS-5, INT-1, REL-1 · ADRs 0003, 0012

## Context
Writes already sync up from the phone through the offline outbox (ADR 0003), idempotently. Nothing
told a phone about changes made elsewhere: a second phone, or the same account edited on the
web later. `GET /sync/changes` was declared in M0 and moved to M9 (ADR 0012); it was the last
route answering 501.

Health integrations (Apple Health, Health Connect) cannot run in Expo Go, which is how the app
is tested today. API-spec open question 3 asked whether they need server endpoints.

## Decision

### Sync pull
1. **An append-only `sync_changes` table of references**: `id` (uuid7), `user_id`, `resource`
   (`workout_session`, `food_log`, `weight_log`, `recovery_log`), `resource_id`, `local_date`.
   No row copies: the phone refetches what changed through the normal read routes, so there is
   one read path and one authorisation check.
2. **One helper, same transaction.** `app/sync.py: record_change()` adds the row in the
   caller's transaction, so a change is recorded exactly when the write commits and never when
   it rolls back. It is called by the workout service (start, every applied op, complete),
   the food log (create, update, delete, day status), weight (upsert, delete) and recovery.
   A duplicate operation returns early and records nothing.
3. **The feed**: `GET /sync/changes?cursor=&limit=` lists the caller's changes after the
   cursor, oldest first, `limit` 1 to 200 (default 200), with `next_cursor` and `has_more`.
   With nothing new, `next_cursor` is the cursor passed in. The uuid7 id is the cursor.
4. **The phone** (`workout/runtime.ts: pullChanges`) pulls when the app becomes active and at
   start-up, after flushing its own outbox. It pages to the end, saves the cursor, and if any
   change is a `workout_session` it re-adopts the server's live session. Every screen that loads data
   (`useLoad`) reloads when it is opened and when the app returns to the foreground, so food,
   weight and recovery changes from elsewhere show up too.
5. **Known limit**: ids are made before commit, so two writes for one user committing out of
   order could put a lower id behind a cursor that has already passed it. Accepted for now:
   one person rarely writes from two devices in the same instant, and the phone refetches its
   live workout on every pull. Marked `shortcut:` in `app/sync.py`. Upgrade path: a
   commit-ordered sequence per user if multi-device use grows.
6. Rows are owned (cross-user test, export and delete lists). No pruning yet: rows are small,
   and a cursor older than a pruning horizon would need a "full resync" answer first.

### Health data (INT-1)
1. **Device-side only. No new endpoints.** A future dev build (`expo-dev-client`) reads steps
   and sleep from HealthKit and Health Connect and writes them through the existing
   `PUT /nutrition/habits/log` with `source: measured` (rule 8).
2. **The person's own entry wins.** An imported value never replaces a `user_entered` one for
   the same day; a later typed value replaces an import.
3. **Steps never add calories.** Logging steps from any source leaves calorie targets unchanged.
   Real activity shows up in the observed maintenance estimate (ADR 0015), which only ever
   proposes a change the person approves.
4. Tested in `test_nutrition.py::test_imported_steps_never_replace_typed_ones_or_add_calories`.

## Consequences
- Every write path must call `record_change()`; a new syncable resource adds a value to
  `SYNC_RESOURCES` and a migration for the check constraint.
- Health import needs a dev build, a HealthKit entitlement, Play's Health Connect declaration and
  new store privacy answers (`docs/store-privacy.md`). Not in M9.
