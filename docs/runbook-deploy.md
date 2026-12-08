# Runbook: hosting the API (DRAFT, never run)

Written from the code before any deploy. Nothing here has been tried on a real host. The hosting region is still a product-owner and legal decision (DPDP Act, `store-privacy.md`).

## What runs

| Piece | How | Notes |
|---|---|---|
| Web | `apps/api/Dockerfile`, default command (uvicorn on port 8000) | Health check: `GET /health`. Scale by adding containers. |
| Worker | Same image, command `celery -A app.workers.celery_app worker --beat --loglevel=INFO` | **Exactly one.** It also runs the daily account purge; two copies would run it twice. |
| Postgres | Managed, point-in-time recovery on | Backups and restore: `runbook-backup.md`. |
| Redis | Managed | Rate limits and the job queue. If it is down, rate limits fall back to per-process memory (security review R2). |
| S3 bucket | Any S3-compatible store, private | Data-export archives only; links expire after 15 minutes. |

Put all of these in the same region.

## Environment (web and worker both)

Secrets go in the host's secret store, never in the repo.

| Variable | Value |
|---|---|
| `FORGE_ENVIRONMENT` | `production` (or `staging`). The API refuses to start with the development JWT or S3 secret, and hides `/docs`, `/redoc` and `/openapi.json` in production. |
| `FORGE_JWT_SECRET` | `openssl rand -hex 32`. Changing it signs everyone out. |
| `FORGE_DATABASE_URL` | `postgresql+psycopg://USER:PASS@HOST:5432/DB`. A host's copied URL usually starts `postgres://`; change the scheme to `postgresql+psycopg://`. Migrations read the same variable. |
| `FORGE_REDIS_URL` | `redis://…` or `rediss://…` (TLS) |
| `FORGE_S3_ENDPOINT_URL` | The provider's S3 endpoint, e.g. `https://s3.<region>.amazonaws.com` for AWS |
| `FORGE_S3_REGION`, `FORGE_S3_BUCKET`, `FORGE_S3_ACCESS_KEY`, `FORGE_S3_SECRET_KEY` | From the bucket. Give the key access to that bucket only. |
| `FORWARDED_ALLOW_IPS` | `*`, **only** if the container is reachable solely through the host's proxy (otherwise the proxy's address range). Sign-up and login limits count per client IP. Without this, every request appears to come from the proxy and the 5-sign-ups-an-hour limit applies to everyone at once. |

Leave the AI coach off (`FORGE_COACH_LLM_ENABLED` unset, $0 cap). The rules coach needs nothing. Turning on Claude is a separate decision: key, monthly cap, red-team run (release checklist).

## First deploy

1. Create Postgres, Redis and the bucket. Turn on point-in-time recovery.
2. Create the web service and the worker from the image, with the environment above.
3. Run the migrations: `alembic upgrade head` (most hosts have a pre-deploy or release command for this).
4. Load the reference data once: `python -m app.seed` (exercise catalogue, programmes, USDA foods). It is safe to run again.
5. Put a domain on the web service (e.g. `api.<your domain>`) and turn on the host's HTTPS. The app does not enforce HTTPS itself.
6. At the proxy, if the host allows it: request bodies up to 10 MB (security review R4), HTTP redirected to HTTPS.
7. Check: `https://api.<your domain>/health` answers; `/docs` returns 404; register a throwaway account from the app, then delete it.
8. Give the app the URL, then build (`apps/mobile/eas.json`):
   `npx eas-cli@latest env:set --name EXPO_PUBLIC_API_URL --value https://api.<your domain> --environment production --visibility plaintext`

## Every deploy

1. `make check` and `make migrate-check` green on the commit.
2. Pre-deploy: `alembic upgrade head`, then the new web and worker containers.
3. `/health` answers.

Rolling back: deploy the previous image. Migrations only go forward (CLAUDE.md rule 12). If a migration broke something, fix it with a new migration rather than downgrading a production database.

## Before launch

- Re-run the backup drill (`scripts/backup-drill.sh`) and the load test (`scripts/loadtest.py`) against staging, not production (release checklist).
- An error tracker and alerts on Redis errors (R2) and 5xx rates are not set up yet.
