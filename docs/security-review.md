# Security review, M9 (internal, DRAFT)

An internal pass by the build, 2026-12-07. **Not a penetration test.** An outside test is a
launch blocker; its scope is at the end.

## Checked and fine

| Area | What was checked |
|---|---|
| Auth | Argon2 password hashes; short-lived access tokens; refresh tokens stored hashed, rotated, family revoked on reuse; same timing for unknown email and wrong password; password change signs out other devices. |
| Ownership | Every router uses the owned-resource dependency and has a cross-user test (rule 4), including the new `/sync/changes` feed. Foreign ids answer 404, never 403, so ids cannot be probed. |
| Input bounds | Pydantic limits on every body; coach message 4,000 chars; food photo 7 MB of base64 checked before decoding, 5 MB after; list pages capped at 200. |
| Rate limits | Register, login, refresh, coach (daily caps and spend guard), barcode lookup. |
| Secrets | Deployed environments refuse the dev JWT secret, a JWT secret under 32 chars and the dev S3 secret at start-up. The model API key is read from the environment only. |
| Errors | One error shape; unexpected errors return a request id, never a stack trace or SQL. |
| Privacy | Export and delete cover every owned table (test lists them, including `sync_changes`); coach gets digests, not raw rows; consent versions recorded. |
| Dependencies | `pip-audit` on the locked runtime dependencies: no known vulnerabilities. `npm audit --omit=dev`: see below. |

## Fixed in M9

1. **Barcode lookup had no rate limit.** It proxies Open Food Facts, so it could be used to
   hammer a third party through us. Now 120 per user per hour (`FORGE_RATE_LIMIT_BARCODE_PER_HOUR`).
2. **The dev S3 secret was accepted in staging and production.** Start-up now refuses it.
3. **Password hashing ran on the event loop**, so a burst of sign-ups or log-ins paused every
   other request on that worker (found by the load test). It now runs in a thread.
4. Stale API description still mentioned routes answering 501; corrected (none remain).

## Recorded, not fixed (decide before launch)

| # | Finding | Risk | Suggested action |
|---|---|---|---|
| R1 | `/docs` and `/openapi.json` are served in production. | Low: the API shape is not secret, but it helps an attacker map it. | **Fixed:** hidden when `FORGE_ENVIRONMENT=production` (test in `test_security.py`); still served in staging. |
| R8 | Behind a load balancer, the client IP used by the sign-up and login limits is the balancer's unless uvicorn trusts its forwarded headers. | Medium: one shared limit for everyone, so a few sign-ups lock out all others. | Set `FORWARDED_ALLOW_IPS` on the host (`runbook-deploy.md`). |
| R2 | If Redis is down, rate limits fall back to per-process memory. | Medium: limits multiply by the number of workers while Redis is out. Never switch off. | Alert on Redis errors; accept. |
| R3 | CORS allows all methods and headers, but only for the configured origin list. | Low: the phone app does not use CORS; only matters for a future web app. | Narrow to the methods used when the web app ships. |
| R4 | No global request-body size cap in the app. | Medium: a huge body is read before Pydantic rejects it. | Set a body limit (e.g. 10 MB) at the reverse proxy or load balancer. |
| R5 | `npm audit --omit=dev` reports 25 issues (1 critical `cross-spawn`, Windows-only; 1 low `node-forge`; the rest moderate in `glob`, `minimatch`, `terser` and the jest chain). | Low: all are build tools, the Expo CLI or test tooling; none ship in the app bundle. Expo pins these versions. | Re-run after each Expo SDK upgrade; do not force-fix. |
| R6 | Account lockout is manual (status `locked`); there is no automatic lockout after failed logins, only the rate limit. | Low with the rate limit. | Review with the pen test. |
| R7 | Sync feed ids are made before commit; two writes committing out of order could hide one from a device that already pulled past it (ADR 0017). | Low: integrity, not confidentiality; the phone refetches its live workout on every pull. | Move to a commit-ordered sequence if multi-device use grows. |

## Penetration test scope (for the outside tester)

- **In scope:** the staging API (all `/api/v1` routes), auth and token handling, ownership
  checks on every resource id, the coach (prompt injection through food names, messages and
  photos; whether it can reveal another person's data or skip safety rules), file and photo
  upload, export and account deletion, rate limits, the mobile app's local storage (tokens in
  the secure store, offline SQLite contents) on a real iPhone and Android phone.
- **Out of scope:** the model provider, Open Food Facts, the hosting provider's own systems,
  denial of service beyond rate-limit checks.
- **Give the tester:** two test accounts, the OpenAPI document, ADRs 0009 (accounts), 0016
  (coach), 0003, 0012 and 0017 (sync), and this review.
- **Exit:** no open critical or high findings; mediums have an owner and a date.
