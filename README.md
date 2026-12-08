# FORGE AI

AI-powered fitness and nutrition app. Working rules are in `CLAUDE.md`, the build order in
`FORGE_AI_BUILD_PLAN.md`, and the binding training and nutrition rules in
`FORGE_AI_SCIENCE_SPEC.md`.

**Status: M9 (release candidate, not released).** A workout can be logged set by set, with or without signal, and syncs without loss or duplicates (ADR 0003, 0012). When equipment is missing, the workout offers ranked, labelled alternatives (ADR 0004, 0013). Finishing a workout stores a next-session suggestion for each exercise, with its reason and evidence, and any new personal records; a short readiness check can trim the day's sets (ADR 0014). The Progress tab shows consistency, estimated strength, weekly hard sets and records. All exercise content and coaching defaults are draft, awaiting expert review. Nutrition sets calorie and macro targets inside safety rails, reads weight as a trend, and proposes maintenance changes for the user to approve. Food can be logged by search, barcode (Open Food Facts) or recipe, offline as well, and a weekly meal plan respects allergens and restrictions (ADR 0015). Foods come from USDA FoodData Central; household measures and all nutrition defaults are drafts awaiting dietitian review. The coach (M8) answers common questions from the user's own data, lists daily insights and proposes changes the user confirms, with every safety rail checked again. By default it is a free rules coach. A Claude chat is built but off, with a $0 cap, until a key and cap are set (ADR 0016). Its questions and rules are drafts (`docs/coach-examples.md`). In M9 the readiness check-in moved to Home, Progress shows 14 days of recovery, a second device picks up changes through `GET /sync/changes` (ADR 0017), and imported health data has a server rule but no import yet. Release gates are drafted in `docs/release-checklist.md`: the security review, load test and backup drill ran on a laptop only; expert, legal and penetration reviews, store submission and **any Android run** are still open.

## Run it

Needs [uv](https://docs.astral.sh/uv/), Node 22 and Xcode, plus either Docker/OrbStack or the
Docker-free local services (ADR 0010).

```bash
make infra            # Postgres, Redis, MinIO in Docker ...
make infra-local      # ... or without Docker (first time: scripts/local-infra.sh install)
make migrate          # apply migrations
make seed             # load the draft exercise catalogue
make api              # the API on :8000
make worker           # second terminal: background jobs (data export, account purge)
make mobile           # third terminal: the app in the iOS simulator
```

## Check it

```bash
make check    # lint, type-check, API and app tests, OpenAPI freshness (needs the services running)
make migrate-check   # upgrade from empty, downgrade to base, upgrade again (test database)
make client   # regenerate docs/openapi.json and packages/api-client
```

## Where things are

| Path | What |
|---|---|
| `docs/erd.md` | Data model |
| `docs/adr/` | Architecture decisions |
| `docs/api-spec.md`, `docs/openapi.json` | API contract |
| `docs/srs.md`, `docs/ux-blueprint.md` | Requirements and screens |
| `docs/runbook-deploy.md`, `docs/runbook-backup.md`, `docs/release-checklist.md` | Hosting, backups, release gates |
| `apps/api/app/domain/` | Pure engines and `science_defaults.yaml` |
| `apps/api/app/modules/` | One folder per module: router, service, repo |
| `apps/mobile/src/theme/` | Design tokens |
| `apps/mobile/src/app/` | Screens (expo-router) |
| `scripts/local-infra.sh` | Postgres, Redis and MinIO without Docker |
