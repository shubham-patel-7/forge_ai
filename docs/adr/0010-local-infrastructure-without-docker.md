# 0010 — Local infrastructure without Docker

Status: accepted (M1)

## Context
M1 is the first milestone that needs PostgreSQL, Redis and S3-compatible storage. Docker was not available on the development machine, and leaving migrations and integration tests unverified was not acceptable.

## Decision
- `scripts/local-infra.sh` installs PostgreSQL 16, Redis and MinIO from conda-forge with micromamba into `~/.local/share/forge-dev` (no administrator rights, nothing system-wide) and starts them on the same ports, users and passwords as `docker-compose.yml`. Application settings are identical either way.
- `make infra-local` / `make infra-local-down` wrap it. `make infra` (Docker) remains the standard path and CI uses containers.
- Tests use their own database (`forge_test`), Redis database 15 and bucket `forge-test`, set in `tests/conftest.py` before the app is imported. Each run drops the schema and rebuilds it with the migrations, so a migration that fails from empty fails the test run.
- Integration tests fail, rather than skip, when the services are not running.

## Consequences
- Two ways to run the same services must be kept in step (ports and credentials live in both files).
- The conda-forge builds are not the exact images used in CI or production. PostgreSQL is pinned to major version 16 in both.
