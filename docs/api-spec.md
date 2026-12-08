# FORGE AI — API specification

Status: **approved at the end of M0; M1 routes are live.** Changes made in M1 are listed at the end.

The machine-readable contract is [`openapi.json`](openapi.json), generated from the FastAPI app by `make openapi`. This page is the human summary. A test fails if the committed `openapi.json` differs from the app, and CI fails if the generated TypeScript client differs from `openapi.json`.

> **Unverified against the product spec.** Spec §20 (endpoint list) was not available. The endpoints the build plan names are all present and are asserted by `tests/unit/test_contract.py`. The rest are the additions the build plan asks for in §1 #11, plus what the ERD needs. Compare with spec §20 before approving.

## Conventions

| Topic | Rule |
|---|---|
| Base path | `/api/v1`. Only `/health` sits outside it. |
| Auth | `Authorization: Bearer <access token>`. Short-lived JWT plus a rotating, single-use refresh token. Reusing a refresh token revokes its whole family. |
| Public routes | `/health`, `/auth/register`, `/auth/login`, `/auth/refresh`, `/data-sources`. Every other route answers `401` without a token (tested for all of them). |
| Ownership | A resource owned by another user answers `404`, the same as a missing one. |
| Errors | `{"error": {"code", "message", "details", "request_id"}}` for every non-2xx response. `403` not allowed (for example under 18), `409` conflicts with current state, `422` validation or a safety rule, `429` too many attempts (`details.retry_after_s`). |
| Request ID | `X-Request-ID` is echoed, or generated when absent. |
| Units | Metric only (`_kg`, `_cm`, `_m`, `_s`, `_kcal`, `_g`). Clients convert for display. |
| Dates | Daily logs use `local_date` plus an IANA `timezone`. Instants are ISO 8601 with offset. |
| Pagination | Cursor based: `?cursor=&limit=` returns `{"items": [...], "next_cursor": ...}`. |
| Idempotency | Offline-writable resources take a client-generated `id` and a `client_op_id`. A repeat returns the first result. Other retryable writes take an `Idempotency-Key` header. |
| Labelled values | Calculated numbers are `{value, unit, source, formula_name, formula_version, caveat}` with `source` one of `measured`, `calculated`, `estimated`, `user_entered`. |
| Safety rails | When a rail changes a result the response carries `rail_notices` so the user is told. |
| Not built yet | No route answers `501` any more: every declared route is built (M9). |
| Coach off | Coach routes answer `503 coach_off` when `coach_enabled` is off. When only the AI path is unavailable (off, no consent, a cap or the breaker), chat is answered by the rules coach and `/coach/food-photo` answers `503 coach_ai_unavailable`. Nothing else depends on them (ADR 0016). |

## Endpoints (114 operations)

### Meta and sync

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| GET | `/api/v1/data-sources` | Licences and attribution | public | M2 (live) |
| GET | `/api/v1/sync/changes` | Pull changes made on other devices | token | M9 (live, ADR 0017) |
| GET | `/health` | Liveness | public | M0 (live) |

### Accounts, consent, export

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| POST | `/api/v1/auth/login` | Exchange credentials for tokens | public | M1 (live) |
| POST | `/api/v1/auth/logout` | Revoke the current token family | token | M1 (live) |
| POST | `/api/v1/auth/refresh` | Rotate the refresh token | public | M1 (live) |
| POST | `/api/v1/auth/register` | Create an account | public | M1 (live) |
| DELETE | `/api/v1/users/me` | Delete the account | token | M1 (live) |
| GET | `/api/v1/users/me` | Current account | token | M1 (live) |
| PATCH | `/api/v1/users/me` | Change email or password | token | M1 (live) |
| GET | `/api/v1/users/me/consents` | Current consent state | token | M1 (live) |
| POST | `/api/v1/users/me/consents` | Record consent | token | M1 (live) |
| POST | `/api/v1/users/me/export` | Start an export | token | M1 (live) |
| GET | `/api/v1/users/me/export/{job_id}` | Export job status | token | M1 (live) |
| GET | `/api/v1/users/me/preferences` | Display preferences | token | M1 (live) |
| PUT | `/api/v1/users/me/preferences` | Replace preferences | token | M1 (live) |

### Profile, screening, assessment

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| GET | `/api/v1/profile` | Onboarding profile | token | M1 (live) |
| PUT | `/api/v1/profile` | Create or replace the profile | token | M1 (live) |
| GET | `/api/v1/profile/assessment` | BMI, BMR, TDEE and body composition | token | M1 (live) |
| GET | `/api/v1/profile/limitations` | Injury and joint limitations | token | M1 (live) |
| PUT | `/api/v1/profile/limitations` | Replace limitations | token | M1 (live) |
| GET | `/api/v1/profile/measurements` | Body measurements | token | M1 (live) |
| PUT | `/api/v1/profile/measurements` | Upsert a measurement for a day | token | M1 (live) |
| GET | `/api/v1/profile/screening` | Current screening flags | token | M1 (live) |
| POST | `/api/v1/profile/screening` | Safety screen | token | M1 (live) |
| POST | `/api/v1/profile/screening/clearance` | Confirm a doctor has cleared the user | token | M1 (live) |

### Exercises and alternatives

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| GET | `/api/v1/exercises` | Search and filter exercises | token | M2 (live) |
| POST | `/api/v1/exercises` | Create a custom exercise | token | M2 (live) |
| POST | `/api/v1/exercises/alternatives` | 3-5 alternatives with fidelity labels, or an honest 'no comparable option' | token | M4 (live) |
| DELETE | `/api/v1/exercises/{exercise_id}` | Soft-delete a custom exercise | token | M2 (live) |
| GET | `/api/v1/exercises/{exercise_id}` | Exercise detail | token | M2 (live) |
| PATCH | `/api/v1/exercises/{exercise_id}` | Edit a custom exercise | token | M2 (live) |
| DELETE | `/api/v1/exercises/{exercise_id}/favourite` | Clear favourite or dislike | token | M2 (live) |
| PUT | `/api/v1/exercises/{exercise_id}/favourite` | Mark favourite or dislike | token | M2 (live) |

### Equipment

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| GET | `/api/v1/equipment` | Equipment master list | token | M2 (live) |
| PUT | `/api/v1/equipment/overrides` | Not accessible today | token | M4 (live) |
| GET | `/api/v1/equipment/profile` | My equipment | token | M2 (live) |
| PUT | `/api/v1/equipment/profile` | Replace my equipment | token | M2 (live) |

### Programmes

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| GET | `/api/v1/programs` | My programmes | token | M2 (live) |
| POST | `/api/v1/programs` | Create a programme | token | M2 (live) |
| POST | `/api/v1/programs/generate` | Rule-based plan | token | M2 (live) |
| GET | `/api/v1/programs/library` | Curated block programmes | token | M2 (live) |
| POST | `/api/v1/programs/library/{program_id}/start` | Start a library programme, resolved to my equipment and limitations | token | M2 (live) |
| DELETE | `/api/v1/programs/{program_id}` | Archive (history is kept) | token | M2 (live) |
| GET | `/api/v1/programs/{program_id}` | Programme with its current version | token | M2 (live) |
| PATCH | `/api/v1/programs/{program_id}` | Edit: creates a new version | token | M2 (live) |
| POST | `/api/v1/programs/{program_id}/activate` | Make this the active plan | token | M2 (live) |
| GET | `/api/v1/programs/{program_id}/versions` | Version history | token | M2 (live) |
| GET | `/api/v1/programs/{program_id}/versions/{version_id}` | One version | token | M2 (live) |

### Workouts and sync

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| GET | `/api/v1/workouts/last-performance` | The latest finished session's working sets for each exercise (for the previous-performance panel) | token | M3 (live) |
| GET | `/api/v1/workouts/active` | The one active session, if any | token | M3 (live) |
| GET | `/api/v1/workouts/history` | Past sessions, newest first | token | M3 (live) |
| POST | `/api/v1/workouts/sets` | Apply an ordered batch of idempotent operations from the client outbox | token | M3 (live) |
| POST | `/api/v1/workouts/start` | Start a session and snapshot the prescription | token | M3 (live) |
| GET | `/api/v1/workouts/today` | Today's planned day, rest and play included | token | M2 (live) |
| GET | `/api/v1/workouts/{session_id}` | One session as it was performed | token | M3 (live) |
| POST | `/api/v1/workouts/{session_id}/complete` | Finish a session | token | M3 (live) |

### Progression and analytics

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| GET | `/api/v1/analytics/consistency` | Training consistency | token | M5 (live) |
| GET | `/api/v1/analytics/strength` | Strength trend | token | M5 (live) |
| GET | `/api/v1/analytics/volume` | Weekly volume per muscle | token | M5 (live) |
| GET | `/api/v1/progression/history` | Past recommendations | token | M5 (live) |
| GET | `/api/v1/progression/recommendations` | Next-session recommendation per exercise, with reason and evidence | token | M5 (live) |
| GET | `/api/v1/progression/records` | Personal records | token | M5 (live) |

### Nutrition, weight, maintenance, food log, diet plans

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| POST | `/api/v1/nutrition/calculate` | Calorie and macro calculator | token | M6 |
| PUT | `/api/v1/nutrition/days/{local_date}` | Mark a day as completely logged | token | M7 |
| GET | `/api/v1/nutrition/diet-plans/current` | Active meal plan | token | M7 |
| POST | `/api/v1/nutrition/diet-plans/generate` | Generate a weekly plan | token | M7 |
| GET | `/api/v1/nutrition/diet-plans/{plan_id}` | One plan with day totals and notes | token | M7 |
| POST | `/api/v1/nutrition/diet-plans/{plan_id}/activate` | Accept a plan | token | M7 |
| GET | `/api/v1/nutrition/diet-plans/{plan_id}/items/{item_id}/swaps` | Same-role foods at the same calories | token | M7 |
| PATCH | `/api/v1/nutrition/diet-plans/{plan_id}/items/{item_id}` | Swap a food or change a portion | token | M7 |
| GET | `/api/v1/nutrition/diet-plans/{plan_id}/shopping-list` | Derived shopping list | token | M7 |
| GET | `/api/v1/nutrition/food-log` | A day's food log with totals | token | M7 |
| POST | `/api/v1/nutrition/food-log` | Log a food (idempotent) | token | M7 |
| DELETE | `/api/v1/nutrition/food-log/{entry_id}` | Delete a log entry | token | M7 |
| PATCH | `/api/v1/nutrition/food-log/{entry_id}` | Edit a log entry | token | M7 |
| POST | `/api/v1/nutrition/goals` | Set a goal (rails enforced) | token | M6 |
| GET | `/api/v1/nutrition/goals/current` | Active goal and targets | token | M6 |
| GET | `/api/v1/nutrition/habits` | Step and sleep targets | token | M6 |
| PUT | `/api/v1/nutrition/habits/log` | Log steps or sleep for a day | token | M6 |
| GET | `/api/v1/nutrition/macros` | Targets for a day, by day type | token | M6 |
| GET | `/api/v1/nutrition/maintenance` | Adaptive maintenance estimate | token | M6 |
| POST | `/api/v1/nutrition/maintenance/{estimate_id}/decision` | Approve or ignore a proposed adjustment | token | M6 |
| GET | `/api/v1/nutrition/summary` | Intake and adherence over a range | token | M7 |
| GET | `/api/v1/nutrition/weight-log` | Weigh-ins with trend weight | token | M1 (live) |
| POST | `/api/v1/nutrition/weight-log` | Upsert a weigh-in | token | M1 (live) |
| DELETE | `/api/v1/nutrition/weight-log/{local_date}` | Remove a weigh-in | token | M1 (live) |

### Foods, recipes, saved meals

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| POST | `/api/v1/foods` | Create a custom food | token | M7 |
| GET | `/api/v1/foods/barcode/{code}` | Barcode lookup | token | M7 |
| GET | `/api/v1/foods/search` | Search foods | token | M7 |
| GET | `/api/v1/foods/recent` | Recently logged foods | token | M7 |
| DELETE | `/api/v1/foods/{food_id}` | Soft-delete a custom food | token | M7 |
| GET | `/api/v1/foods/{food_id}` | Food detail | token | M7 |
| PATCH | `/api/v1/foods/{food_id}` | Edit a custom food | token | M7 |
| GET | `/api/v1/meals/saved` | Saved meals | token | M7 |
| POST | `/api/v1/meals/saved` | Save a meal | token | M7 |
| DELETE | `/api/v1/meals/saved/{meal_id}` | Delete a saved meal | token | M7 |
| GET | `/api/v1/recipes` | My recipes | token | M7 |
| POST | `/api/v1/recipes` | Create a recipe | token | M7 |
| DELETE | `/api/v1/recipes/{recipe_id}` | Delete a recipe | token | M7 |
| GET | `/api/v1/recipes/{recipe_id}` | Recipe detail | token | M7 |
| PUT | `/api/v1/recipes/{recipe_id}` | Replace a recipe | token | M7 |

### Recovery

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| GET | `/api/v1/recovery/logs` | Recovery logs | token | M5 (live) |
| PUT | `/api/v1/recovery/logs/{local_date}` | Upsert a day's recovery log | token | M5 (live) |
| GET | `/api/v1/recovery/summary` | Readiness for today | token | M5 (live) |

### Coach

| Method | Path | Purpose | Auth | Built in |
|---|---|---|---|---|
| GET | `/api/v1/coach/actions` | Proposals awaiting my decision | token | M8 |
| POST | `/api/v1/coach/actions/{action_id}/confirm` | Confirm a proposal (safety rails are re-checked here) | token | M8 |
| POST | `/api/v1/coach/actions/{action_id}/decline` | Decline a proposal | token | M8 |
| POST | `/api/v1/coach/analyze` | Cross-domain review | token | M8 |
| POST | `/api/v1/coach/chat` | Ask the coach | token | M8 |
| GET | `/api/v1/coach/conversations` | Conversations | token | M8 |
| DELETE | `/api/v1/coach/conversations/{conversation_id}` | Delete a conversation | token | M8 |
| GET | `/api/v1/coach/conversations/{conversation_id}` | Messages | token | M8 |
| GET | `/api/v1/coach/recommendations` | Daily action plan | token | M8 |
| GET | `/api/v1/coach/status` | Which coach answers, and what to ask | token | M8 |
| POST | `/api/v1/coach/food-photo` | Suggest foods from a meal photo (AI coach only; nothing is logged) | token | M8 |

## Behaviour that the contract fixes now

- **`POST /workouts/sets`** takes an ordered batch of operations (`upsert_set`, `delete_set`, `swap_exercise`, `add_exercise`, `reorder`, `flag_exercise`, `session_state`). Each result is `applied`, `duplicate`, `stale_ignored` or `rejected`. See ADR 0003.
- **`POST /workouts/start`** answers `409` with the existing session when one is already active.
- **`ExerciseSession.done`** is read-only and derived from sets. There is no way to write it.
- **`SetLog.metrics`** is a union discriminated by `modality` (`distance_time`, `jump`, `throw`, `cardio_zone`, `assisted_reps`, `free_activity`).
- **`PATCH /programs/{program_id}`** creates a new immutable version. Earlier versions stay readable.
- **`POST /exercises/alternatives`** returns 3 to 5 results with a fidelity label and differences, or `no_comparable_option` with the nearest regression and progression. A score of 1.0 is not representable.
- **`POST /profile/screening`** accepts answers and stores only the outcome flags. It returns a list, because one special-situations submission can raise several flags. Answers are scored by position for the named `questionnaire_version` (`parq-style-1`: 7, `scoff-style-1`: 5, `special-situations-1`: 5).
- **`POST /nutrition/calculate`** and **`POST /nutrition/goals`** return `withheld` or rail notices instead of unsafe targets.
- **`POST /coach/actions/{action_id}/confirm`** is the only path by which a coach proposal changes data. It runs the owning service, so every safety rail is checked again; a refusal leaves the proposal `failed` with the reason and changes nothing. Proposals expire after 48 h.
- **`Preferences.exercise_calories_added`** only accepts `false` (ADR 0005).

## Changes made in M1 (after the M0 approval)

| Change | Why |
|---|---|
| `POST/GET/DELETE /nutrition/weight-log` built in M1; `trend_weight_kg` stays `null` until M6 | BMI, BMR and TDEE need body weight, which lives only in `weight_logs`. |
| `POST /profile/screening` returns a list | Several special situations can apply at once. |
| New `POST /profile/screening/clearance` | The science spec limits intensity "until the user confirms clearance"; nothing could confirm it. |
| `GET /profile` answers `404 profile_not_found` until onboarding is saved; `details` carries the `date_of_birth` and `timezone` given at registration | A client finishing onboarding on another device needs them for `PUT /profile`. |
| `Preferences.bmr_equation` (`mifflin_st_jeor` default, `katch_mcardle`) | Build plan §1 #7: the user may choose; Katch-McArdle is only used with measured or user-entered body fat. |
| `Assessment.whtr_band` and `Assessment.safety_notices` | So the user is told when a safety rule shapes what they see (body metrics hidden, weight-loss goal unavailable). |
| `Measurement.source` is `measured`, `user_entered` or `estimated` | A measurement cannot be `calculated`. |
| Documented `403`, `409`, `429` | Age gate, email taken, rate limit. |

## Changes made in M2

| Change | Why |
|---|---|
| `ExerciseSummary.review_status` (`draft`, `reviewed`, `custom`) | So unreviewed content is labelled. |
| `Exercise.data_source` may be `null` | A user's own exercise has no licensed source. |
| `WeekInput` gains `intensity_band`, `focus`, `notes` | An edit would otherwise lose them. |
| Equipment accepts only the state `available` | The five states arrive in M4. |
| `409 library_unavailable`, `409 onboarding_required`, `422 unsafe_prescription`, `422 low_intensity_only` | Refusals the planner can give. |
| The export adds custom exercises and programme trees | They are the user's data. |

## Changes made in M3

| Change | Why |
|---|---|
| New `GET /workouts/last-performance?exercise_ids=…` | The "last time" panel, cached on the phone with today's plan. |
| `ExerciseSummary.rir_floor` (1 for heavy barbell squat, bench and deadlift, else 0) | So the app never offers failure or 0 in reserve there. The server enforces it too (science spec §2.3). |
| `ExerciseSession.skipped` | A session rebuilt from the server must know a whole exercise was skipped. |
| `DeleteSetOp.exercise_session_id` is required | A delete must leave a tombstone even if the set never arrived. |
| `POST /workouts/start`: `exercise_session_ids` must match the slots that have an exercise; a repeat with the same id returns the same session; `409 session_in_progress` carries the existing session; `422 rest_day`, `422 wrong_exercise_count`, `409 id_conflict` | Idempotent start, one live session per user. |
| `POST /workouts/sets` answers per operation: `applied`, `duplicate`, `stale_ignored`, `rejected` (+ reason). Late operations on a completed session are accepted. | Exactly-once, out-of-order safe, and a workout finished offline still syncs. |
| `GET /workouts/today` returns `active_session_id` | The Train tab shows Resume. |
| `GET /sync/changes` moved to M9 | Not needed for M3's exit criteria. |
| The export adds workout sessions, exercises, sets and client operations | They are the user's data. |
| Instants are returned in UTC (`Z`) | A retry used to return a different offset. |

## Changes made in M4

| Change | Why |
|---|---|
| `UserEquipmentEntry.state` is one of `available`, `limited`, `busy`, `occasional`, `unavailable` | The five states (ADR 0013). Plans rely only on the first three. |
| `PUT /equipment/overrides` replaces the day's "not accessible today" list; `422 invalid_date` if the date is not today (±1 day for time zones), `422 unknown_equipment`, `404` for someone else's workout | One list per local date. |
| `POST /exercises/alternatives` is live. `409 onboarding_required` before a profile exists; `404` for an exercise or workout the user cannot see. `unavailable_equipment` takes equipment slugs. `engine_version` is `alternatives-1`. | Build plan §5.3. |
| `GET /exercises?available_only=true` counts `occasional` equipment and ignores `unavailable` | "What can I do with what is here". |
| The export adds `user_equipment_state` | It is the user's data. |

## Changes made in M6 + M7 (ADR 0015)

| Change | Why |
|---|---|
| Every nutrition, food, recipe and saved-meal route above is live; none answers 501. | M6 and M7 were built together. |
| New: `GET /foods/recent`, `GET /nutrition/diet-plans/{plan_id}`, `GET /nutrition/diet-plans/{plan_id}/items/{item_id}/swaps`, `PATCH /nutrition/diet-plans/{plan_id}/items/{item_id}` (swap a food or change a portion; `422 swap_not_allowed` if the new food breaks a hard filter). | Recent foods first; editing a plan without regenerating it. |
| `POST /nutrition/food-log` answers 201 when created and 200 for a repeat of the same `client_op_id` and id; `409` if the id belongs to a different entry. The entry freezes its nutrients. | Offline outbox (ADR 0003); history is immutable. |
| `FoodLog.food_item_id` is returned (null for recipes and barcode products). | "Save as meal" needs it. |
| `GET /foods/barcode/{code}`: the user's own food first, then the cached Open Food Facts product, then a live lookup. `404 barcode_not_found` when there is no product with full nutrition; `503` when Open Food Facts cannot be reached. | Only the barcode leaves the server. |
| `POST /nutrition/goals` clamps to the rails and lists each one that changed the result; `GET /nutrition/macros` answers `404 no_active_goal` without a goal; `POST /nutrition/diet-plans/generate` answers `409 no_active_goal` and `422 diet_type_missing`. | Rails are visible, never silent. |
| A maintenance decision on someone else's estimate is `404`, a second decision `409`. | Proposals are the user's to approve. |
| Weight-log writes recompute the whole trend (`ewma_daily:1`). | One method for every point. |

## Changes made in M9 (ADR 0017)

| Change | Why |
|---|---|
| `GET /sync/changes?cursor=&limit=` is live. It returns references, oldest first: `{changes: [{resource, id, local_date}], next_cursor, has_more}`, `resource` one of `workout_session`, `food_log`, `weight_log`, `recovery_log`. `next_cursor` stays the same when nothing is new; a bad cursor is `422 invalid_cursor`; limit 1 to 200. The app refetches what changed. | A second device sees changes without polling every resource. Only the caller's own changes appear. |
| `PUT /nutrition/habits/log` with `source: measured` (an import) never replaces a value the person typed for that day, and steps never change calorie targets. | Rule 8; INT-1. |
| `GET /foods/barcode/{code}` is rate limited per user (120 an hour by default): `429` past it. | It calls Open Food Facts for us. |
| The `planned()` 501 helper is gone. | Nothing left to plan. |

## Open questions

1. Spec §20: any endpoint named there that is missing here?
2. Photo food recognition: in M7 or later? No endpoint is declared for it yet.
3. ~~Health integrations: device-side only, or server endpoints?~~ **Answered in M9 (ADR 0017):** device-side only. Imports use `PUT /nutrition/habits/log` with `source: measured`; no new endpoints.
4. Password reset and email verification need an email provider. Which one, and is it in M1?
