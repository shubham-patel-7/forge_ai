# Runbook: backup and restore (DRAFT)

Owner: whoever runs operations. Status: drafted in M9, drilled on a laptop only. Hosting is not
chosen yet, so provider steps below are placeholders to fill in.

## What must be backed up

| Store | What | Loss if gone |
|---|---|---|
| Postgres | accounts, consents, every log, programmes, audit | everything; this is the product |
| S3 bucket | export archives only (food photos are never stored) | nothing lasting; exports are rebuilt on request |
| Redis | rate-limit counters, Celery queue | nothing lasting; rebuilds itself |

## Targets (proposed; confirm with the hosting choice)

- **RPO** (data you can lose): 5 minutes. Needs point-in-time recovery (WAL archiving) from the
  managed Postgres provider, plus a nightly logical dump kept 30 days.
- **RTO** (time to be back): 1 hour.
- Backups are encrypted at rest and stored in a different account or region from production.

## Drill, monthly and before launch

`scripts/backup-drill.sh` dumps a database with `pg_dump`, restores it into a scratch database
with `pg_restore`, compares exact row counts of every table and drops the scratch copy. It
refuses a URL containing `prod`: drill against a snapshot restored from production backups,
never against production itself.

    scripts/backup-drill.sh postgresql://forge:forge@localhost:5432/forge

Record each run below. A FAIL blocks release until explained.

| Date | Where | Result |
|---|---|---|
| 2026-12-07 | laptop, dev database | PASS: 62 tables, 26,840 rows, 1.4 MB dump, 4 s |

## Restoring for real

1. Stop writes: scale the API to zero, or put it in maintenance mode at the load balancer.
2. Restore with the provider's point-in-time recovery to a **new** instance, to just before the
   incident. Never restore over the damaged database; keep it for investigation.
3. Run `alembic current` against the new instance. It must match the deployed code's head;
   if not, deploy the matching code version, do not run migrations backwards.
4. Run the row-count comparison from the drill against the last nightly dump to sanity-check.
5. Point the API at the new instance, scale back up, check `/health` and log in with a test
   account.
6. Account deletions done after the restore point must be replayed, so deleted data stays
   deleted (privacy obligation). The restored copy no longer knows about them: read the deletion
   jobs in `account_jobs` from the **damaged** database (or the last dump after the restore
   point) and re-run each one that completed after the restore point.
7. Write an incident note: cause, data window lost, who was told.

## Not covered yet

- Provider choice, WAL archiving setup and backup encryption keys.
- A drill on production-sized data.
