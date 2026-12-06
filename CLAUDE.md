# FORGE AI

AI-powered fitness and nutrition app (iOS, Android, web). Full spec: the FORGE AI Master Product Requirements. Build order and exit criteria: `FORGE_AI_BUILD_PLAN.md`. Read that plan before starting any milestone.

## Stack
- Mobile: React Native + TypeScript + Expo (expo-router, expo-sqlite for offline)
- API: Python, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic
- Data: PostgreSQL, Redis, Celery, S3-compatible storage
- Infra: Docker, GitHub Actions. Observability: Sentry, OpenTelemetry

## Layout
- `apps/api/app/modules/<name>/` router → service → repo (one module per spec module)
- `apps/api/app/domain/` pure deterministic engines (no DB, no network, no LLM)
- `apps/api/app/coach/` LLM orchestration only
- `apps/mobile/` Expo app; `packages/api-client/` is generated from OpenAPI, never hand-edited
- `docs/` ERD, SRS, API spec, ADRs

## Commands
`make dev` · `make test` · `make lint` · `make migrate` · `make seed`

## Non-negotiable rules
1. **Deterministic core.** Calculations (BMR, TDEE, macros, nutrients, progression, alternatives scoring) live in `domain/` as pure functions with tests. The LLM never computes or invents numbers and never overrides safety rules.
2. **App works without AI.** Workout tracker, calculators and food logger must not depend on the coach.
3. **Real data only.** No mock data or static screens in shipped paths. Fixtures only in tests and seed scripts.
4. **Authorisation on every resource.** Use the shared owned-resource dependency; every router gets a cross-user access test.
5. **Idempotent writes.** Workout and food-log writes use client-generated UUIDs and `client_op_id`; duplicates must be harmless.
6. **History is immutable.** Program edits create new versions; sessions snapshot what was prescribed; substitutions keep original and performed exercise IDs.
7. **Exercise "done" is derived** from its sets (completed or skipped), never a stored toggle.
8. **Label data honestly.** Store `source` (measured / calculated / estimated / user_entered) and formula version on calculated values.
9. **Metric storage, local-date daily logs.** Convert units at the edge.
10. **No medical diagnosis.** Safety floors and caps are config values; do not weaken them without asking.
11. **Licensing.** Every food and exercise record has a `data_source`. Do not import data without a recorded licence and attribution.
12. **Migrations always.** Never edit a merged migration; add a new one.
13. **Science spec is binding.** `FORGE_AI_SCIENCE_SPEC.md` defines all training/nutrition defaults and safety rules. Put every number in `science_defaults.yaml` with evidence grade and source. Never hard-code a coaching constant. Never weaken a safety rail (section 2) without asking.
14. **Programmes are blocks of weeks made of slot templates** (intent + movement pattern, resolved per user's equipment), not fixed exercise lists. Exercises are logged by `logging_modality` (sprints, jumps, throws, zone-2, timed, free activity as well as load × reps). Day intensity tags (`heavy|moderate|easy|play|rest`) drive nutrition day types and recovery spacing. Speed/power work follows "quality over fatigue": no failure or RIR prompts.
15. **Third-party content is a design example only.** Never copy wording, branding or imagery from reference PDFs or apps into seed data; write original programmes.
16. **Think like a coach.** Prefer conservative, adherence-friendly, evidence-based choices. Warm-up sets are excluded from volume and progression. Interpret weight by trend, never a single weigh-in. Never describe an estimate as a measurement.

## Workflow
- One milestone at a time; plan mode first; stop at the milestone boundary and summarise.
- Write tests first for anything in `domain/`.
- Before finishing a task: lint, type-check, tests, migration upgrade from empty DB, OpenAPI client regenerated.
- Record architecture decisions as `docs/adr/NNNN-title.md`.
- If the spec is ambiguous or unsafe, ask; do not guess silently.
