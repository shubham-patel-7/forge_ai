# FORGE AI — Build Plan for Claude Code

Source: *FORGE AI Final Master App Development Plan* (the spec). This plan turns the spec into an ordered, verifiable build. Where this plan and the spec disagree, section 1 says why. Everything else in the spec stands.

---

## 0. How to use this document

- Work **one milestone at a time** (section 6). Do not start a milestone until the previous one's exit criteria pass.
- At the start of each milestone: enter plan mode, re-read the milestone, list the files you will touch, then build.
- A milestone is done only when: its exit criteria pass, tests are green in CI, migrations apply cleanly on an empty DB, and `docs/` is updated (ERD, OpenAPI, ADRs).
- **`FORGE_AI_SCIENCE_SPEC.md` is binding.** Every training and nutrition default (volume, rep ranges, protein, deficits, safety floors, screening, coach behaviour) comes from it, lives in `science_defaults.yaml` with an evidence grade and source, and is covered by its golden tests (section 9). Section 2 (safety) may not be weakened without asking. A qualified exercise professional and dietitian must review it before launch.
- Real database records and working backend logic only. No static screens, no mock data in shipped code paths (spec §24). Fixtures belong in tests and seed scripts.
- Stop at each milestone boundary and summarise: what shipped, what was deferred, open questions.

---

## 1. Decisions to confirm before coding (and spec corrections)

These are issues found while reading the spec. Defaults are given so work is not blocked; flag any you disagree with.

| # | Issue | Default taken in this plan |
|---|---|---|
| 1 | **Spec §24 "first release" is the full 15-step journey, but §3 of the closing notes ships in V1–V2.1 increments.** | Treat §24 as the **V2 definition of done**. Ship V1 (M1–M3) as an internal alpha first. |
| 2 | **Two roadmaps** (11 phases in §22 vs 7 release milestones). | Merged into M0–M9 below. |
| 3 | **Equipment availability is both a hard filter and a 15% scoring weight** in the alternatives engine. Once filtered, every candidate scores the same on availability, so the weight does nothing. | Keep the hard filter. Re-purpose the 15% as **"resistance adequacy / practicality"** (can the available equipment load the target muscle sensibly for this user's level). Document in an ADR. |
| 4 | **Epley e1RM** is unreliable at high reps. | Compute for sets of 1–10 reps only; flag results as low-confidence above 10; store the formula name and version. |
| 5 | **Activity-multiplier TDEE + exercise calories** risks double counting. | Default: multiplier already includes planned training; never add logged workout calories on top. Make this an explicit setting with help text. |
| 6 | **Safety scope is unspecified** (minors, pregnancy, eating-disorder risk, medical conditions, calorie floors). | Launch **18+ only**. Onboarding safety screen. Hard calorie floor and max weekly loss rate, both config values to be reviewed by a qualified professional. Show "not medical advice" copy. No diagnoses (spec §16). |
| 7 | **"Alternative equation preference"** for BMR (spec §3) is vague. | Default Mifflin-St Jeor with a sex-based constant; user may choose Male / Female / "Average of both" constant. Use Katch-McArdle only when body fat is **measured or user-entered**, never when estimated. |
| 8 | **Data licensing.** IFCT, USDA FoodData Central, Open Food Facts, exercise media each have different terms (Open Food Facts is ODbL with attribution and share-alike obligations). | Add a `data_source` table with licence and attribution text. Legal check before any bulk import. Exercise demo media needs a licensed or self-produced source. |
| 9 | **"Inspired by Phorme."** | Take the coaching concept only. No copying of branding, copy, UI or content. |
| 10 | **Privacy law.** The user base is likely India-first (DPDP Act 2023) with possible global reach. | Consent records, export, deletion and purpose limitation are built in from M1. Confirm hosting region. |
| 11 | **Missing endpoints in spec §20.** No profile update, token refresh, equipment state, food-log CRUD, recipes, recovery, data export/delete, sync. | Added per milestone below. |
| 12 | **LLM provider and mobile auth method not chosen.** | Provider-agnostic `LLMClient` interface (M8). Email + password with argon2id, short-lived JWT access token, rotating refresh token. Social login deferred. |

---

## 2. Architecture

**Modular monolith.** One FastAPI deployable, one PostgreSQL database, one Celery worker image. Modules talk through in-process service interfaces, never by reaching into another module's tables.

```
React Native (Expo, TypeScript)
  ├─ SQLite + outbox (offline workout + food log)
  └─ generated API client (from OpenAPI)
          │  HTTPS / REST /api/v1
FastAPI (Pydantic v2)
  ├─ modules/  (routers → services → repositories)
  ├─ domain/   (PURE deterministic engines, no I/O)
  ├─ coach/    (LLM orchestration, tool layer, guardrails)
  └─ workers/  (Celery tasks)
PostgreSQL · Redis · S3-compatible storage
```

**Principle: deterministic core, AI on top.** Everything in `domain/` is a pure function with golden tests. The LLM can *explain and propose*, never compute nutrition values, override safety rules, or write data without an explicit confirmed tool call. The workout tracker, calculators and food logger work with the AI service switched off.

### Module list (maps to spec's 12 modules)

`auth`, `profiles` (assessment + body composition), `programs` (planning), `exercises`, `workouts` (live tracking), `equipment`, `alternatives`, `progression`, `metabolic`, `foods`, `nutrition` (logging, macros, diet plans), `analytics`, `recovery`, `coach`.

### Domain engines (pure Python, in `domain/`)

| Engine | Responsibility |
|---|---|
| `body.py` | BMI, WHtR, Navy body-fat estimate, fat/lean mass |
| `metabolic.py` | BMR (Mifflin, Katch-McArdle), TDEE, goal calorie targets |
| `macros.py` | Protein/fat/carb/fibre targets, calorie reconciliation |
| `maintenance.py` | Adaptive maintenance calibration |
| `progression.py` | Double / linear / RIR progression, e1RM, deload flags |
| `alternatives.py` | Hard filters + weighted scoring + explanation |
| `planner.py` | Rule-based program generation from templates |
| `diet.py` | Meal plan assembly from the food DB within macro targets |

---

## 3. Repository layout

```
forge-ai/
├─ CLAUDE.md                     # short working rules for Claude Code
├─ FORGE_AI_BUILD_PLAN.md        # this file
├─ docs/
│   ├─ srs.md  erd.md  ux-blueprint.md  api-spec.md
│   ├─ adr/NNNN-title.md         # architecture decision records
│   └─ data-sources.md           # licences + attribution
├─ apps/
│   ├─ api/
│   │   ├─ app/
│   │   │   ├─ main.py  config.py  deps.py  security.py
│   │   │   ├─ db/ (base.py, session.py, models/ per module)
│   │   │   ├─ modules/<name>/ (router.py, schemas.py, service.py, repo.py)
│   │   │   ├─ domain/           # pure engines
│   │   │   ├─ coach/            # llm client, tools, guardrails, prompts
│   │   │   └─ workers/
│   │   ├─ alembic/  tests/ (unit/, integration/, golden/)
│   │   └─ pyproject.toml
│   └─ mobile/                   # Expo app
│       ├─ app/                  # expo-router screens
│       ├─ src/ (api/, db/, sync/, features/, components/, theme/)
│       └─ package.json
├─ packages/api-client/          # generated from OpenAPI
├─ data/                         # seed sources, import scripts (not committed if large)
├─ docker-compose.yml  Makefile
└─ .github/workflows/ (api.yml, mobile.yml)
```

---

## 4. Cross-cutting engineering rules

**Data**
- UUID primary keys (UUIDv7 where available) so clients can create IDs offline.
- Store all measurements in metric; convert at the edge. User picks display units.
- Every user-owned table has `user_id`, `created_at`, `updated_at`, and `deleted_at` where soft delete is needed.
- Shared master data (exercises, foods) is separate from user-owned custom records. Custom items reference a canonical item via `canonical_id` to prevent duplicates (spec §6).
- Daily logs (weight, food, sleep) are keyed by the user's **local date** plus stored timezone, not UTC date.
- Every calculated value stores `source = measured | calculated | estimated | user_entered` plus formula name and version (spec §4: distinguish measured from estimated).

**API**
- Versioned `/api/v1`. Pydantic request/response models everywhere. Standard error shape. Cursor pagination.
- Every state-changing endpoint that can be retried accepts an `Idempotency-Key` or a client-generated resource ID.
- Resource-level authorisation in one shared dependency (`get_owned_or_404`). A cross-user access test exists for every router.

**Security / privacy** (spec §21)
- argon2id, rotating refresh tokens, rate limiting (Redis), secrets via env/secret manager, audit log for sensitive actions.
- Health data encrypted at rest (managed DB + disk encryption; app-level encryption for free-text notes is an ADR decision).
- Consent records, data export (JSON), account deletion (async job) built in M1, not retrofitted.

**Observability**
- Sentry, OpenTelemetry traces, structured JSON logs with request IDs. No health data in logs.

**Quality gates in CI**
- `ruff`, `mypy --strict` on `domain/`, `pytest` with coverage floor on `domain/` (≥90%), Alembic upgrade-from-empty and downgrade test, OpenAPI diff check, `tsc --noEmit`, ESLint, mobile unit tests.

---

## 5. Key design notes

### 5.1 Plan versioning and history preservation

- `training_programs` → many immutable `program_versions` → `program_days` → `program_day_exercises`.
- Editing a program creates a new version. Old versions are never mutated.
- Starting a workout **snapshots** the prescription into `workout_sessions` / `exercise_sessions` (planned sets, reps, load, original exercise ID). History therefore never changes when a plan is edited or an exercise is substituted.
- A substitution stores both `planned_exercise_id` and `performed_exercise_id` plus the reason, so progression history can follow the right exercise.

### 5.2 Live workout sync (the hardest part of V1)

- Client creates UUIDs for sessions, exercise sessions and set logs.
- Local SQLite is the source of truth during a workout. Every meaningful change writes locally first, then appends to an **outbox**.
- `POST /workouts/sets` accepts an ordered batch of operations, each with a `client_op_id`. The server records processed op IDs (unique per user) and returns the previous result for duplicates.
- Conflict rule: per-set last-writer-wins on `client_updated_at`, server receive time as tie-break. Server never recomputes set values; it recomputes derived data (volume, e1RM, PRs).
- One active session per user (partial unique index). A second device starting a session gets `409` with the existing session.
- Every set has a `set_type`: `warmup | working | drop | failure`. Warm-up sets never count toward volume, PRs, e1RM or progression. RIR/RPE is stored per working set because the progression engine and RIR-adjusted e1RM depend on it.
- Exercise-level "done" is **derived**: true only when every set is `completed` or `skipped` (spec §7). It is never a stored toggle.
- Sync status indicator in the UI; retries with exponential backoff; survives app kill and reboot.

### 5.3 Alternatives engine

1. **Hard filters** (exclude, with a reason retained for explanations): equipment not available in the user's current state, contraindication matches the user's limitations, difficulty beyond the user's level by more than one step.
2. **Scoring** with configurable weights (initial values from spec §8):

| Component | Weight | How |
|---|---|---|
| Primary muscle similarity | 25% | Cosine similarity over a muscle-activation vector per exercise |
| Movement pattern similarity | 25% | Pattern distance matrix (push-horizontal, push-vertical, pull-horizontal, pull-vertical, squat, hinge, lunge, etc.) plus laterality, plane, loading profile |
| Training objective | 20% | Match of strength / hypertrophy / endurance suitability tags |
| Resistance adequacy (replaces "equipment availability", see §1 #3) | 15% | Can available equipment load this movement adequately? |
| Difficulty / experience | 10% | Distance from user level |
| Preference | 5% | Favourites, history, dislikes |

3. **Fidelity label** on every result: `close`, `partial` or `loose`, with a list of differences. Never presented as identical (spec §8). If the best score is below a threshold, return an honest "no genuinely comparable option" with the closest regression/progression.
4. **Curated overrides:** `exercise_equivalencies` holds expert-reviewed pairs (with `reviewed_by`, `reviewed_at`). Reviewed pairs outrank computed ones.
5. **Explanations are template-generated** from the score components. The LLM may paraphrase but cannot change them.
6. A **gold set** of ~100 reviewed mappings lives in `tests/golden/` and the weights are tuned against it, not by feel.

### 5.4 Progression engine

- Inputs: last N sessions for the exercise, target rep range, RIR/RPE, completion, user-chosen method.
- Output is a structured `Recommendation { action, new_load, new_reps, reason_code, evidence[], confidence, method, version }`, stored in `progression_history`. The human-readable reason is generated from `reason_code` + `evidence`.
- Methods are strategy classes behind one interface: double progression (default), linear, RIR-based.
- Rules that never bend: no load increase unless all prescribed sets were completed at the top of the rep range at acceptable RIR; no recommendation on fewer than the minimum data points; pain or injury flag blocks increases.
- Deload assessment: flag when performance drops across ≥2 sessions together with rising fatigue or low sleep. Flag for review, not an automatic change.

### 5.5 Metabolic and maintenance engine

- BMR, BMI, WHtR, fat mass, lean mass: straight from spec §4 and §10, each with unit tests against hand-checked values.
- Goal targets: configurable conservative defaults, e.g. fat loss as a percent deficit capped by a maximum weekly loss rate, muscle gain as a small surplus. Hard floor from §1 #6.
- **Macros:** protein as g/kg on a configurable basis (body weight, or lean mass when known, or goal weight when the user has a high body-fat level), fat with a floor g/kg and a percent range, carbs fill the remainder. Calories from macros reconcile to the target within ±2% (property-tested).
- **Adaptive maintenance** (differentiator):
  1. Trend weight = exponentially smoothed daily morning weight.
  2. Use a window of at least 14 days (prefer 21+) with ≥80% of days both weighed and food-logged. Otherwise return `insufficient_data` with the reason.
  3. Observed expenditure = mean logged intake − (trend weight change × energy density) / days. Energy density is configurable (default ~7700 kcal/kg) and flagged as an approximation.
  4. Blend with the formula estimate using a weight that rises with data quality. Cap any single adjustment (default ±10%).
  5. Ignore days with implausible intake; down-weight the first week after a diet or program change and after large travel/water swings.
  6. Output is a **proposal**. The user approves, ignores, or switches auto-adjust on or off (spec §10).

### 5.6 Food data

- `food_items` holds canonical foods with nutrients stored **per 100 g**; `food_servings` stores gram conversions (cup, piece, katori, roti...). Logged quantities are stored in grams with the serving the user picked.
- Raw vs cooked are separate records linked by a `state` field and, where known, a yield factor.
- Every food row has a `data_source_id`. User-created foods stay in the user's namespace and can be flagged for review.
- Diet plans are assembled from DB foods; the totals are computed in code. The LLM never supplies a nutrient value.
- Photo recognition: vision model proposes foods and portions → mapped to DB items → **user must confirm** before anything is logged.

### 5.7 Coach (LLM) design

- `LLMClient` interface with one adapter per provider. Strict tool schemas.
- **Read tools** (return deterministic data): `get_profile`, `get_today_workout`, `get_exercise_history`, `get_progression_recommendation`, `get_maintenance_estimate`, `get_nutrition_summary`, `get_alternatives`, `get_recovery_summary`.
- **Write tools** are *proposals* that return a pending action the user confirms in the UI: `propose_workout_change`, `propose_calorie_target`, `propose_meal_plan`, `propose_exercise_swap`.
- Guardrails: per-user rate and cost caps, max tool-call depth, output validator that checks any number quoted against tool results, refusal path for medical diagnosis, prompt-injection handling for user-supplied text, full audit in `recommendation_audit_logs`.
- Circuit breaker + feature flag so the rest of the app is unaffected when the LLM is down.
- Tests: the AI cannot report a workout that does not exist (spec §23), cannot change a target without a confirmed action, cannot read another user's data.

### 5.8 Programme blocks, slot templates and logging modalities

Added after reviewing a real coaching programme (science spec §4.2 and §11). The spec's "load × reps" model is not enough for athletic programmes.

- **Logging modalities.** Each exercise has a `logging_modality`: `load_reps`, `bodyweight_reps`, `assisted_reps`, `timed`, `distance_time` (sprints: distance, time, effort %), `jump` (contacts, height/box height), `throw` (implement weight, reps, distance), `cardio_zone` (duration, zone or HR, distance), `mobility`, `free_activity` (duration + RPE). `set_logs` keep typed columns for the common fields (`reps`, `load_kg`, `duration_s`, `distance_m`, `rir`) plus validated `metrics` JSONB per modality (Pydantic discriminated union). The live-workout UI renders the right inputs per modality.
- **Modality-aware engines.** Volume for plyometrics is ground contacts and for sprints is metres; progression uses sprint time at distance, jump height/contacts, zone-2 pace at heart rate; speed/power slots never show RIR or failure prompts and offer a "quality dropped, stop" suggestion.
- **Blocks.** `program_versions` → `program_weeks` (phase name, volume multiplier, intensity band, focus, notes) → `program_days` (intensity tag `heavy|moderate|easy|play|rest`) → `template_slots`. The progression engine applies the week's modifiers. A planned deload week is part of the block, not a reactive suggestion.
- **Slots, not fixed exercises.** A slot has intent, category, allowed movement patterns and a prescription. The planner resolves slots to exercises using the user's equipment and limitations; the alternatives engine provides fallbacks (no track → hill, bike, treadmill or sled; no box → step-ups or low-impact jumps).
- **Programme library.** A small set of curated, reviewed block programmes (original or licensed content only) that users can start; resolved and personalised per user. Third-party content such as the reference PDF is a design example only.
- **Day types drive nutrition.** The day intensity tag selects the day-type macro target (carb periodisation); weekly averages must reconcile to the weekly target. Habit targets (steps, sleep) are stored per goal.
- **Rest and play days** are explicit plan items with their own cards and logging.

---

## 6. Milestones

Sizing is relative (S ≈ 1–2 weeks, M ≈ 2–4, L ≈ 4–6 for a focused small team). Per the spec, real estimates come after the SRS/ERD/API docs exist.

### M0 — Foundation (spec Phase 1) · Size M

**Do first: the ERD, because everything depends on it.**

Deliverables
1. `docs/erd.md`: full Mermaid ER diagram for all entities in spec §19 with keys, indexes, constraints, ownership and soft-delete rules. Add the tables the spec omitted: `data_sources`, `consents`, `client_operations` (idempotency), `exercise_muscles`, `exercise_patterns`, `user_equipment_state`, `workout_sessions` snapshots, `refresh_tokens`, `audit_logs`, `program_weeks`, `template_slots`, `habit_targets`, `day_type_macro_targets`, plus `logging_modality` and per-modality metrics on set logs (see §5.8).
2. `docs/srs.md`: functional requirements, user stories and acceptance criteria derived from spec §3–§16 and §23.
3. `docs/api-spec.md` + OpenAPI skeleton covering every endpoint in spec §20 plus the additions in §1 #11.
4. `docs/ux-blueprint.md`: screen list, navigation map (5 tabs and submenus from spec §17), and the active-workout interaction flow.
5. ADRs: modular monolith boundaries, ID strategy, sync protocol, alternatives weights, activity/TDEE policy, safety defaults, data licensing, LLM provider abstraction.
6. Monorepo scaffold: FastAPI app with `/health`, Alembic initialised, Expo app with navigation shell, `docker-compose` (Postgres, Redis, MinIO), Makefile (`make dev|test|lint|migrate|seed`), GitHub Actions running lint, type-check, tests, migration check, OpenAPI client generation.

Exit criteria: `make dev` brings everything up from a clean clone; CI is green; ERD and OpenAPI reviewed and approved by the product owner. **No feature code before approval.**

### M1 — Accounts, profiles, onboarding, assessment (Phase 2) · Size M · *V1*

Backend: register / login / refresh / logout, `GET/PATCH /users/me`, profile + preferences, consent recording, data export and delete jobs, rate limiting, audit log. Pure engines `body.py` and the BMR/TDEE part of `metabolic.py` with golden tests. `GET /profile/assessment` returning BMI, BMR, TDEE, WHtR, fat/lean mass with `source` tags.

Mobile: auth screens with secure token storage, multi-step onboarding (every field in spec §3, optional fields skippable), safety screen, profile editing, Home shell.

Exit criteria: a new user completes onboarding and sees correct, source-labelled BMI/BMR/TDEE; user A cannot read user B's data (automated test); export and delete work; refresh-token rotation tested.

### M2 — Exercise library and programs (Phase 3) · Size L · *V1*

Data: exercise schema with muscle activation vectors, movement patterns, equipment, contraindications. Seed ~300–500 reviewed exercises (licensed or original content only), equipment master list with seed script and import validation.

Backend: exercise search/filter (pg_trgm + filters), custom exercise CRUD with ownership and duplicate prevention via `canonical_id`, favourites, program CRUD with immutable versions, `planner.py` rule-based generator for the six categories in spec §5 using templates by goal, experience, days and equipment, `POST /programs/generate`, `GET /workouts/today`.

Mobile: library (search, filters, detail with media), custom exercise forms, plan list/detail/editor, add/replace/reorder exercises, generate-program flow.

Also in M2 (see §5.8): block programmes (multi-week phases with volume/intensity modifiers and a planned deload week), slot-based day templates, day intensity tags, a small curated programme library (original content, e.g. a 4-week athletic-lean block modelled on science spec §11), and exercise types for sprints, jumps, throws, kettlebell work, zone-2 cardio, mobility and free activity.

Exit criteria: the reference block resolves to valid exercises for both a full-gym user and a home user with no track, box or medicine ball; generated plans only include exercises the user's equipment supports, respect days per week and duration, include every field required by spec §5; editing a plan creates a new version and leaves earlier versions untouched.

### M3 — Live workout tracking and offline sync (Phase 4) · Size L · *V1 ships*

Backend: start / set-ops / complete / history endpoints, `client_operations` idempotency, one-active-session constraint, derived completion rules, session snapshots, history queries.

Mobile: expo-sqlite repository layer, outbox + sync worker, checklist UI per set (checkbox, reps, weight, RIR/RPE, notes, skip, add set) with warm-up/working set types and **modality-aware entry** (sprint distance/time/effort, jump contacts/height, throws, timed holds, zone-2 duration/HR, free-activity duration + RPE), skip/reorder/replace exercise, rest timer with notifications, pause/resume, elapsed time, progress percentage, previous-performance panel, workout history.

Exit criteria (all automated where possible):
- Kill the app mid-workout → resume with all data.
- Airplane mode for the whole workout → sync later with no duplicates and no loss.
- Same operation delivered twice or out of order → single correct result.
- Exercise-level "done" cannot be set without all sets completed or skipped.
- Editing the program afterwards does not change past sessions.

**Release gate: V1 internal alpha.**

### M4 — Equipment and smart alternatives (Phase 5) · Size L · *V1.1*

Backend: `equipment` master, `user_equipment` with the five states in spec §8, `PUT /equipment/profile`, per-session "not accessible today" overrides, `alternatives.py`, `POST /exercises/alternatives`, curated `exercise_equivalencies` import, explanation templates, 3–5 results with fidelity labels, honest "no comparable option" responses.

Mobile: equipment manager, "Equipment unavailable" action from the active workout with a one-tap swap that preserves history (§5.1).

Exit criteria: gold-set test passes (top-3 contains an expert-approved alternative for ≥90% of cases, and zero results that violate hard filters); every spec §8 example mapping behaves as described; no-equipment alternatives appear when suitable; contraindicated exercises never appear; sprint, jump and throw slots resolve to safe fallbacks (hill, bike, treadmill, sled, step-up, low-impact jumps) when a track, box or medicine ball is missing.

### M5 — Progressive overload and analytics (Phase 6 + part of 10) · Size M · *V1.2*

Backend: `progression.py` strategies, modality-specific progression (sprint times, jump height/contacts, zone-2 pace at HR, ground-contact caps), application of block-week modifiers and planned deloads, e1RM (Epley with the rep cap), PR detection, volume calculations, `progression_history`, analytics endpoints (`strength`, `volume`), post-workout and pre-workout recommendations with reasons.

Mobile: recommendation chips in the active workout, strength and volume charts, PR list, consistency view.

Exit criteria: table-driven tests for every action (increase, hold, reduce, add reps, change sets, deload flag); no increase without meeting criteria; each recommendation carries evidence and a reason; recomputing from history is deterministic.

### M6 — Calories, macros, adaptive maintenance, weight tracking (Phase 7 + part of 10) · Size M · *V1.3*

Backend: full `metabolic.py` and `macros.py`, deficit input as a rate or absolute kcal (clamped by the safety rails), day-type (heavy/easy/rest) carb-periodised targets whose weekly average reconciles, habit targets (steps, sleep), goal setting, calorie target history, `POST /nutrition/calculate`, `GET /nutrition/maintenance`, `POST /nutrition/goals`, `GET /nutrition/macros`, `POST /nutrition/weight-log`, `maintenance.py` with proposal flow, a Celery job that evaluates weekly.

Mobile: calorie and maintenance calculators, macro dashboard, weight logging with trend line, review-and-approve screen for adjustments, auto-adjust toggle.

Exit criteria: calculators match reference values; macro calories reconcile (property test over thousands of random profiles); maintenance returns `insufficient_data` when the window is too short or sparse; simulated 8-week datasets with known true TDEE recover it within a stated tolerance; safety floor and weekly-loss cap are enforced.

### M7 — Food database, logging, diet planner (Phase 8) · Size L · *V1.4*

Backend: food import pipelines (USDA FDC, Indian Food Composition Tables, Open Food Facts) with licence and attribution rows, `GET /foods/search` (trigram + ranking, regional foods first when relevant), gram-based logging, saved meals, recipes with computed nutrients, barcode lookup, `POST /nutrition/food-log` and CRUD, `diet.py` plan generator (diet type, allergies, budget, region, meals per day, cooking time) returning meals with quantities, calories and macros, substitution and portion tools, weekly planning, shopping list.

Mobile: daily food tracker, search and barcode scan, custom food and recipe builders, meal plan views with swap and portion edit, shopping list.

Exit criteria: nutrient totals match hand calculation; raw vs cooked never mixed up; allergens and restrictions are hard filters in the planner; plan macros land within tolerance of targets; photo recognition (if included here) never logs without confirmation.

### M8 — Unified AI coach (Phase 9) · Size L · *V2*

Backend: `LLMClient`, tool layer (§5.7), `coach/chat`, `coach/analyze`, `coach/recommendations`, conversations and messages, `coaching_context` builder, cost and rate limits, audit log, feature flag and circuit breaker, the cross-domain insight rules from spec §16 (e.g. fast weight loss plus declining performance → flag for review).

Mobile: chat UI with tool-result cards and confirm/decline for proposed changes, daily action plan on Home.

Exit criteria: every example query in spec §15 works against real data; red-team tests (invented workouts, other users' data, overriding safety floors, prompt injection through food names and notes) all fail safely; app works fully with the coach disabled.

### M9 — Recovery, integrations, hardening, release (Phases 10–11) · Size L · *V2.1*

Recovery logs (sleep, fatigue, soreness) feeding progression and the coach; optional Apple Health / Health Connect integration; progress dashboard polish; security review and penetration test; load testing of sync and search; backup/restore drill; accessibility pass; beta programme; store submissions with health-data privacy disclosures.

Exit criteria: every item in spec §23 passes; the 15-step journey in spec §24 works end to end on real data, on both iOS and Android.

---

## 7. Testing strategy

- **Unit / golden:** every engine in `domain/` with hand-verified cases from published equations.
- **Property-based (Hypothesis):** macro reconciliation, unit conversions, adherence-window logic, idempotent set operations.
- **Integration:** FastAPI + real Postgres in CI containers; authorisation matrix test iterating over every route.
- **Simulation:** synthetic users with known true TDEE and noisy logging to validate maintenance calibration; synthetic workout histories for progression.
- **Sync / offline e2e:** Maestro or Detox flows for kill-app, airplane-mode, duplicate and reordered delivery.
- **AI safety:** a fixed adversarial prompt suite run in CI against a stubbed LLM, plus periodic runs against the live model.
- **Migrations:** upgrade from empty, upgrade from previous release snapshot, downgrade where supported.

---

## 8. Main risks

| Risk | Mitigation |
|---|---|
| Offline sync bugs cause lost or duplicated sets | Build M3 first among hard parts; idempotency and e2e tests as exit criteria |
| Exercise data quality and media licensing | Source decisions in M0; expert review of equivalencies; gold set |
| Maintenance estimate trusted too much | Proposal-only, data-quality gating, clear "estimate" labelling |
| Health-safety exposure (eating disorders, minors, medical conditions) | 18+ gate, safety screen, floors and caps, professional review of defaults |
| Food data gaps for regional foods | Prioritise IFCT import, user-created foods with review queue |
| LLM cost and unreliability | Caps, caching, circuit breaker, deterministic fallback everywhere |
| Scope | Milestone gates; V1 alpha before any nutrition or AI work |

---

## 9. First Claude Code session (paste this)

> Act as an experienced strength coach and sports nutritionist who builds software. Read `CLAUDE.md`, `FORGE_AI_BUILD_PLAN.md` and `FORGE_AI_SCIENCE_SPEC.md`; the science spec is binding, and its safety rules (section 2) cannot be weakened. Where evidence is graded C, treat the value as a configurable default, never a hard-coded constant. Execute **M0 only**. In the ERD, include the fields the science spec requires (set_type, screening flags, evidence-graded config, muscle activation vectors, joint-stress and contraindication tags, complete-logged-day flag, data-source licences, block weeks and slot templates, logging modalities, day-intensity tags, day-type macro targets, habit targets). Start in plan mode and show me the plan. Then produce, in this order: (1) `docs/erd.md` with a Mermaid ER diagram and a table-by-table constraint list covering all entities in the spec §19 plus the additions listed in M0; (2) ADRs for the decisions in section 1; (3) OpenAPI skeleton and `docs/api-spec.md`; (4) the monorepo scaffold with docker-compose, Makefile and CI. Do not write feature code. When finished, list every assumption you made and every question for me.
