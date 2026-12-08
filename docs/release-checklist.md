# Release checklist and journey (DRAFT §23 and §24)

**DRAFT.** The master PRD's §23 and §24 are not in the repo, so these were drafted in M9 from the
build plan, the SRS and science spec §10. The product owner should confirm or replace them.
Status as of M9, 2026-12-07. ✅ done · ⚠️ done with a limit · ❌ open · 👤 needs a person.

## §23 Release checklist

### Automated (run on every change: `make check`, `make migrate-check`)

| Item | Check | Status |
|---|---|---|
| Deterministic core (SYS-1) | domain tests, import-rule test | ✅ |
| Works without AI (SYS-2, NFR-3) | coach-off test | ✅ |
| Ownership on every route (SYS-4) | cross-user tests per router, isolation matrix | ✅ |
| Idempotent, order-proof writes (SYS-5) | workout and food-log replay tests | ✅ |
| Safety rails not weaker than SS §2 (SYS-9) | config rail test | ✅ |
| Export and delete cover every table (SYS-10) | `test_export_delete.py` | ✅ |
| Migrations from empty, up and down | `make migrate-check` | ✅ |
| OpenAPI and client in step | drift test | ✅ |
| Quality gates (NFR-6) | lint, mypy, ≥ 90% `domain/` coverage | ✅ |
| AA contrast (NFR-5) | `contrast.test.ts`, every text colour on every surface | ✅ |
| The 15-step journey through the API | `tests/integration/test_journey.py` | ✅ |
| Coach red-team suite (COA-5) | fake model in CI | ⚠️ never run against a live model |

### Scripts and reviews run in M9

| Item | Where | Status |
|---|---|---|
| Security review | `docs/security-review.md` | ⚠️ internal only; R1–R7 to decide |
| Load test of sync and search (REL-1, NFR-2) | `docs/load-test.md` | ⚠️ laptop: passes at 50 people at once, not at 200 |
| Backup and restore drill | `docs/runbook-backup.md` | ⚠️ laptop dev database only |
| Accessibility pass (NFR-5) | labels, roles, 48 pt targets, Dynamic Type, contrast | ⚠️ VoiceOver order not checked with VoiceOver on |
| Dependency audit | `pip-audit`, `npm audit --omit=dev` | ✅ none in shipped code (see security review R5) |

### Needs a person (launch blockers outside the code)

| Item | Owner | Status |
|---|---|---|
| Exercise professional review of SS §2, §4, §5 and the alternatives gold set | 👤 coach | ❌ see `review-packet.md` |
| Dietitian review of SS §2, §6, §7, diet-plan output, Indian portions and yields | 👤 dietitian | ❌ |
| S&C coach review of sprint and plyometric defaults | 👤 S&C coach | ❌ |
| Citations re-verified, grades adjusted | 👤 coach + dietitian | ❌ |
| Legal review: screening wording, disclaimers, referral copy, terms, privacy policy, data licences, DPDP Act | 👤 legal | ❌ |
| Outside penetration test | 👤 security firm | ❌ scope in `security-review.md` |
| Hosting region, managed Postgres with point-in-time recovery, Redis, S3 | 👤 product owner | ❌ steps drafted in `runbook-deploy.md`, never run |
| Load test and backup drill re-run on staging | 👤 ops | ❌ |
| Store privacy answers | 👤 product owner + legal | ❌ draft in `store-privacy.md` |
| Apple and Google developer accounts, listings, screenshots, age rating | 👤 product owner | ❌ |
| Beta | 👤 product owner | ❌ plan in `beta-plan.md` |
| **Android: build and walk the journey on a real Android phone** | 👤 + build | ❌ **release blocker; never run** |
| Real iPhone (not only the simulator) | 👤 + build | ❌ |
| Production build (EAS) instead of Expo Go | 👤 Apple and Expo accounts + build | ⚠️ configured, never built: `apps/mobile/eas.json` (remote build numbers, auto-increment). The `eas-build-pre-install` hook fails a production build unless `EXPO_PUBLIC_API_URL` is a hosted HTTPS address. `ios.config.usesNonExemptEncryption: false` (standard HTTPS only); legal to confirm. Steps: `eas-cli env:set` the API URL, then `eas-cli build --platform ios --profile production --auto-submit` to TestFlight. |
| AI coach: key, monthly cap, switch on, live red-team run | 👤 product owner | ❌ off by default; the app ships without it |

## §24 The 15-step journey, on a new account

Each step is a block in `test_journey.py` (API) and is walked by hand on a phone before release.

| # | Step | Passes when | API test | iOS simulator | Android |
|---|---|---|---|---|---|
| 1 | Register | account created, signed in | ✅ | | ❌ |
| 2 | Consent | terms and health-data consent recorded with version | ✅ | | ❌ |
| 3 | Safety screening | answers stored, clear result shown | ✅ | | ❌ |
| 4 | Assessment | BMI, BMR, TDEE shown, labelled as estimates | ✅ | | ❌ |
| 5 | Equipment | owned equipment saved | ✅ | | ❌ |
| 6 | Generate a programme | programme made from equipment and goal, activated | ✅ | | ❌ |
| 7 | Readiness check | check-in from Home saved; poor readiness trims, never cancels | ✅ | ✅ M9 | ❌ |
| 8 | Log a workout offline, then sync | sets saved with no network, land once when back online; another device sees the change | ✅ | ✅ M9: a set logged on a second device appeared after the app came back to the foreground | ❌ |
| 9 | Swap an exercise | performed exercise changes, planned one kept | ✅ | | ❌ |
| 10 | Finish | recommendation with a reason, and records | ✅ | | ❌ |
| 11 | Goal and targets | calorie and macro targets set | ✅ | | ❌ |
| 12 | Log food by search and barcode | both entries in today's log with totals | ✅ (barcode service stubbed) | | ❌ |
| 13 | Weigh in, trend, maintenance | trend from two weigh-ins; maintenance says it needs more data | ✅ | | ❌ |
| 14 | Ask the coach, confirm a proposal | swap proposed, nothing changes until confirmed | ✅ (rules coach) | | ❌ |
| 15 | Export, then delete | export holds every table; account locked out at once | ✅ | | ❌ |

**iOS simulator, 2026-12-08:** steps 7 and 8 checked by hand in M9 (Home check-in saved and hid itself; Progress showed it in the recovery card; a second device's set reached the open workout). The other steps were each checked on the simulator in their own milestone (M1–M8), but **the full journey on one new account has not been walked by hand yet**.

Found on the walk, fixed the same day: (1) screens did not refresh after midnight while the app stayed open; every loaded screen now reloads when the app returns to the foreground. (2) Train offered "Resume workout" under today's plan for a workout left open the day before; it now says which day's workout is open and asks to finish it first.
