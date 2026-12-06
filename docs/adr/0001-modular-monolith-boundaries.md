# 0001 — Modular monolith boundaries

Status: proposed (M0) · Build plan §2

## Context
The product has 14 modules that share one user and one database. A small team needs one deployable, but the modules must not tangle, because the workout tracker, calculators and food logger have to work with the AI coach switched off (rule 2).

## Decision
One FastAPI deployable, one PostgreSQL database, one Celery worker image.

- `app/modules/<name>/` holds `router.py → service.py → repo.py` plus `schemas.py`. A module's repository is the only code that touches that module's tables.
- Modules call each other through **service functions**, never through another module's repository or models.
- `app/domain/` is pure Python: no database, no network, no clock, no LLM. Inputs and config are passed in. `mypy --strict` and a ≥ 90% coverage floor apply here.
- `app/coach/` is the only place that may import an LLM client. Nothing outside `coach/` imports from `coach/`.
- `app/workers/` holds Celery tasks that call services.

Allowed dependency direction: `router → service → repo`, `service → domain`, `service → other module's service`, `coach → services (read tools, proposal tools)`.

## Enforcement
An import-rule test (`tests/unit/test_architecture.py`) fails CI when `domain/` imports SQLAlchemy, FastAPI, httpx or `coach`, or when anything outside `coach/` imports `coach`.

## Consequences
- Cross-module joins are done in services, which costs some query efficiency; accepted until profiling in M9 says otherwise.
- Splitting a module into its own service later is possible because the seams already exist.
