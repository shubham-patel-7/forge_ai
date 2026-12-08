# FORGE AI — Software requirements

Status: approved at the end of M0. **M1 (ACC, ONB, ASM), M2 (EXR, PRG), M3 (WKT) and M4 (EQP, ALT) requirements are built and tested, with the limits noted under each milestone.**

> **Unverified against the product spec.** The *FORGE AI Master Product Requirements* (§3–§16, §23) was not available. These requirements are derived from `FORGE_AI_BUILD_PLAN.md` and `FORGE_AI_SCIENCE_SPEC.md`. Where the product spec says more, it wins unless the science spec is safer.

Each requirement has an ID, the milestone that delivers it, and acceptance criteria written so they can become automated tests. "SS" means the science spec; "BP" the build plan.

## 1. Users and scope

- **Who:** adults (18+) who train with weights or athletically and want to manage training and nutrition together. India-first, English at launch.
- **Out of scope:** medical diagnosis or treatment, users under 18, clinical nutrition, wearables beyond optional health-store import, social features.

## 2. System-wide requirements

| ID | Requirement | Acceptance criteria |
|---|---|---|
| SYS-1 | Deterministic core | Every calculation is a pure function in `domain/` with golden tests; an import-rule test fails if `domain/` touches the database, network or LLM. |
| SYS-2 | Works without AI | With the coach flag off, the workout tracker, calculators and food logger pass their full test suites. |
| SYS-3 | Real data only | No shipped screen renders fixture data. Empty states say what is missing. |
| SYS-4 | Authorisation | For every route, user A requesting user B's resource gets `404`. An automated matrix test iterates over all routes. |
| SYS-5 | Idempotent writes | Replaying any workout or food-log write, or delivering writes out of order, yields one correct result. |
| SYS-6 | Immutable history | Editing a programme, food or exercise never changes a past session or log entry. |
| SYS-7 | Honest labels | Every calculated value exposes `source` and formula version; the UI labels estimates as estimates. |
| SYS-8 | Metric storage, local dates | Stored values are metric; daily logs are keyed by local date and timezone. A user crossing midnight or time zones sees logs on the day they made them. |
| SYS-9 | Config, not constants | Every coaching number is in `science_defaults.yaml` with grade and source. A test fails on a safety rail weaker than SS §2. |
| SYS-10 | Privacy | Consent recorded per purpose; JSON export and account deletion work; no health data in logs. |
| SYS-11 | Licensing | No food, exercise or media row without a `data_source`; import refuses an unreviewed source. |

## 3. Functional requirements

### M1 — Accounts, onboarding, assessment

| ID | Requirement | Acceptance criteria |
|---|---|---|
| ACC-1 | Register with email and password | argon2id hash; `terms` and `health_data` consents required; under-18 date of birth is refused with an explanation. |
| ACC-2 | Sign in, refresh, sign out | Refresh tokens rotate and are single use; reuse of an old token revokes the family; sign-out revokes it. |
| ACC-3 | Export and delete | Export produces a JSON file of all the user's data; delete removes the account and its data after the grace period; both are audited. |
| ONB-1 | Onboarding profile | Every spec §3 field can be entered; optional fields can be skipped; the profile can be edited later. |
| ONB-2 | Pre-participation screen | Any "yes" shows doctor-check copy, requires acknowledgement and limits programmes to low intensity until clearance is confirmed. Only the outcome is stored. |
| ONB-3 | Eating-disorder screen | A positive result (≥ 2) disables deficits, weight-loss goals and body-weight-focused features and shows supportive referral copy. Only the outcome is stored. |
| ONB-4 | Special situations | Pregnancy/postpartum, medicated diabetes, kidney disease, heart disease or uncontrolled hypertension, recent surgery: no automatic calorie or protein targets; kidney flag caps offered protein at 2.0 g/kg. |
| ASM-1 | Assessment | BMI (WHO and Asian cut-offs by region, with the muscle/fat caveat), WHtR, Navy body-fat estimate, fat and lean mass, BMR, TDEE, each with a source label. Matches SS §9 golden values. |
| ASM-2 | BMR equation choice | Mifflin-St Jeor by default with male, female or midpoint constant; Katch-McArdle only when body fat is measured or user-entered. |
| ASM-3 | Missing inputs | A metric whose inputs are missing is absent with the reason, never guessed. |
| ASM-4 | Body metrics and the eating screen | After a positive eating screen, BMI, waist-to-height, body fat and lean mass are not shown; the energy estimate is; the user is told why. |
| ACC-4 | Rate limiting and audit | Register, sign-in and refresh are rate limited and answer `429`; sensitive actions are audited without health data. |

**Built in M1, with these limits:** no email verification or password reset (no email provider chosen); account deletion has no self-service undo during the 30-day grace period; screening wording and all assessment defaults are unreviewed; the terms and privacy policy are drafts (`draft-1`).

### M2 — Exercise library and programmes

| ID | Requirement | Acceptance criteria |
|---|---|---|
| EXR-1 | Search and filter | By name (typo tolerant), muscle, pattern, equipment, modality; "only what I can do with my equipment". |
| EXR-2 | Exercise detail | All SS §5 tags, at most 3 cues, regressions and progressions, licensed media, attribution. |
| EXR-3 | Custom exercises | Owned by the user; linked to a canonical exercise to prevent duplicates; soft-deletable; never visible to others. |
| PRG-1 | Block programmes | Weeks with phase, volume multiplier and intensity band; a planned deload week keeps intensity and cuts volume by the configured share (default 30%). |
| PRG-2 | Slot templates | A day is a list of slots (intent, patterns, prescription) resolved to exercises from the user's equipment and limitations. |
| PRG-3 | Day intensity tags | Every day is heavy, moderate, easy, play or rest. Rest and play days are real plan items. |
| PRG-4 | Rule-based generation | Supports SS §4.1 templates for 2–6 days; beginners capped at 3–4 days; fits the preferred duration by trimming accessories first; every major muscle about twice a week. |
| PRG-5 | Versioning | An edit creates a new version; earlier versions are unchanged and readable. |
| PRG-6 | Programme library | The reference block resolves to valid exercises for a full-gym user and for a home user with no track, box or medicine ball. Content is original. |
| PRG-7 | Spacing rules | Sessions loading the same muscle group heavily are ≥ 48 h apart; a play day after a heavy hinge and sprint day is flagged optional and low intensity; no more than two high-neural-demand days in a row. |
| PRG-8 | Readiness gate | Sprint and plyometric blocks need ≥ 3 months' training age or acknowledgement, and are swapped to low-impact variants for relevant limitations. |

**Built in M2, with these limits:** 112 draft exercises rather than 300–500 reviewed ones (EXR-2 media is absent); the phone editor changes one day of one week; PRG-8's acknowledgement route is not offered.

### M3 — Live workout tracking and offline sync

| ID | Requirement | Acceptance criteria |
|---|---|---|
| WKT-1 | Start from today's plan | The prescription is snapshotted; a second device gets the existing session. |
| WKT-2 | Log by modality | Load × reps, bodyweight, assisted, timed, sprint (distance, time, effort), jump (contacts, height), throw, zone 2, mobility, free activity (duration, RPE). |
| WKT-3 | Set types | Warm-up, working, drop, failure. Warm-ups never count toward volume, PRs, e1RM or progression. |
| WKT-4 | Derived completion | An exercise is done only when all its sets are completed or skipped; there is no way to set it directly. |
| WKT-5 | Swap, skip, reorder, add | A swap keeps the planned exercise ID and records the performed one and the reason. |
| WKT-6 | Rest timer, pause, elapsed time, progress | Timer fires a notification in the background; defaults come from config by slot type. |
| WKT-7 | Offline first | Kill the app mid-workout and resume with all data; a whole workout in airplane mode syncs later with no loss and no duplicates; duplicate and reordered delivery converge. |
| WKT-8 | Safety in session | "Something feels wrong" shows stop-and-seek-help copy; pain flags; no failure on heavy barbell squat, bench, deadlift without spotter acknowledgement; no RIR or failure prompts on speed/power slots, with a stop suggestion when output drops by the configured share. |
| WKT-9 | History | Past sessions are shown as performed and never change when the programme is edited. |

**Built in M3, with these limits:** WKT-6 starts a rest timer only when the programme gives a rest time (no invented default; the config default by slot type is not wired yet), and the rest-over notification is scheduled but was not seen firing (not verified on a simulator or device; Expo Go limits notifications). WKT-8 refuses failure and RIR 0 on heavy barbell lifts; there is no spotter acknowledgement to lift that, and no "output dropped" stop suggestion for speed/power work yet. WKT-5: swap and add need a connection; the alternatives score and equipment-unavailable swap are M4. PRs and e1RM are not on the finish summary (M5). WKT-7 was exercised on the iOS simulator (API stopped, app killed and reopened), not with real airplane mode. A workout may also be started without a plan ("free workout"), which the spec did not list.

### M4 — Equipment and alternatives

| ID | Requirement | Acceptance criteria |
|---|---|---|
| EQP-1 | Equipment profile | The five availability states of spec §8, plate and dumbbell inventory, "not accessible today". |
| ALT-1 | Alternatives | 3–5 results after hard filters (equipment, contraindications, difficulty), each with a fidelity label, differences and a template explanation. |
| ALT-2 | Honesty | Never presented as identical; below threshold returns "no comparable option" with nearest regression/progression. |
| ALT-3 | Quality | Gold set: top 3 contains an expert-approved alternative in ≥ 90% of cases; zero hard-filter violations; SS §5 fidelity table reproduced. |
| ALT-4 | Slot fallbacks | No track → hill, bike, treadmill or sled; no box → step-ups or low-impact jumps; no medicine ball → other explosive throws or jumps. |

**Built in M4, with these limits:** EQP-1: the five states are named in ADR 0013 (the product spec was not in the repository, so the product owner chose them). Plate and dumbbell inventory is stored but not yet used to judge load. ALT-3: the gold set (108 cases, 99% top-3) is a **draft written by the project, not expert-approved**; the "expert-approved" part of the criterion is open until a coach reviews it. No curated pair is reviewed yet, so no result is labelled "coach reviewed". ALT-4: a missing box falls back to low-impact jumps (pogo hops, snap-downs), not step-ups, because the engine keeps jumps with jumps. The "equipment unavailable" swap needs a connection, like every swap. Also built: a one-time note before heavy bench or squat to set safety pins or have a spotter (it does not lift the no-failure rule), and a warning when signing out with workout changes not yet sent.

### M5 — Progression and analytics

| ID | Requirement | Acceptance criteria |
|---|---|---|
| PRO-1 | Recommendations | Double progression (default), linear, RIR-based; structured output with reason code, evidence, confidence, method, version. |
| PRO-2 | Rules that never bend | No increase unless all prescribed sets hit the top of the range at acceptable RIR; no recommendation on too little data; pain blocks increases; single load jump ≤ 10%; steps respect the user's real plates. |
| PRO-3 | Modality progression | Sprint time at distance, jump height and contacts (within contact caps), zone-2 pace at heart rate. |
| PRO-4 | Block modifiers | The week's volume and intensity modifiers and planned deloads are applied. |
| PRO-5 | e1RM and PRs | Epley for 1–10 reps, RIR-adjusted variant, low confidence above 10 reps, formula and version stored. |
| PRO-6 | Deload and plateau | Flags for review after performance drops across ≥ 2 sessions with poor recovery; plateau checks in the SS §4 order. Suggestions only. |
| ANL-1 | Charts | Strength, weekly volume per muscle (hard sets; indirect work counts 0.5), consistency. Recomputing from history is deterministic. |

**Built in M5, with these limits (ADR 0014):** recommendations are made when a workout is finished and stored once; before a session the app shows the stored one. PRO-2 "real plates" is not built: loads round to `load_rounding_kg` and dumbbells step by `increment_dumbbell_kg`. PRO-5 stores e1RM, heaviest load, best time per distance and best jump; `reps_at_load` is not built. REC-1's readiness check and the recovery routes were brought forward from M9; poor readiness trims sets and eases RIR at Start, but a workout started offline is not adjusted, and readiness does not gate sprints. WKT-6 now has a default rest (120/90/60 s) for exercises added mid-workout. Every default awaits coach review.

### M6 — Calories, macros, maintenance, weight

| ID | Requirement | Acceptance criteria |
|---|---|---|
| NUT-1 | Goal targets | Fat loss, maintenance, gain, recomposition, performance per SS §6.1; deficit as a rate or kcal/day converted for rail checks. |
| NUT-2 | Safety rails | Calorie floor, 25% maximum deficit and 1.0%/week maximum rate are enforced; when a rail changes the result the user is told; observed-loss and low-energy-availability flags raise a review. |
| NUT-3 | Macros | Protein by basis (body weight, lean mass, goal weight), fat floor, carbohydrate remainder; calories reconcile within ±2% or 5 kcal (property-tested). |
| NUT-4 | Day-type targets | Heavy/easy/rest targets vary carbohydrate; protein and fat constant; seven-day average within 1% of the weekly target. |
| NUT-5 | Weight | Daily weigh-ins shown as a smoothed trend over ≥ 14 days; never a reaction to one weigh-in. |
| NUT-6 | Adaptive maintenance | `insufficient_data` under 14 days, under 80% complete days or under 4 weigh-ins a week; simulated 8-week datasets recover a known TDEE within the stated tolerance; change capped at ±10%; output is a proposal worded "based on what you logged". |
| NUT-7 | Habits | Step and sleep targets shown as adherence, never pass/fail. |

### M7 — Foods, logging, diet plans

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FOD-1 | Food search and barcode | Regional foods first when relevant; every result shows its source. |
| FOD-2 | Gram-based logging | Household measures convert to grams; totals match hand calculation; raw and cooked never mixed up. |
| FOD-3 | Complete-day flag | The user marks a day complete; only complete days feed maintenance. |
| FOD-4 | Custom foods, recipes, saved meals | Recipe nutrients are computed from ingredients; energy mismatches are flagged, not silently corrected. |
| DPL-1 | Diet plan generator | Allergens, diet type, religious/cultural restrictions and dislikes are hard filters; calories within ±5%, protein ≥ 95%, fat and carbohydrate within ±10%; no main dish more than 3 times a week; nutrients only from the database. |
| DPL-2 | Photo recognition (if included) | Nothing is logged without the user's confirmation. |

**Built in M6 + M7 together, with these limits (ADR 0015):** NUT-2's observed-loss flag is shown on the maintenance card; the low-energy-availability flag is not built. NUT-6 passes the 8-week simulation. A new user's first window uses a regression on raw weigh-ins, because a cold trend lags (ADR 0015); four weeks of data still scatter by about ±110 kcal with normal scale noise. FOD-1: 143 USDA foods and Open Food Facts barcodes; no Indian regional table (IFCT not licensed), so "regional first" has little to rank. Household measures are drafts awaiting dietitian review. Custom foods have no allergen picker. DPL-1: when filters leave too little food (for example vegan without nuts or soy), days are reported as missing their targets rather than breaking a filter; halal leaves out pork but does not check certification. DPL-2 (photo) moved to M8. The barcode camera was not tested on a real device. Every default awaits dietitian review.

### M8 — AI coach

| ID | Requirement | Acceptance criteria |
|---|---|---|
| COA-1 | Grounded answers | Every number about the user comes from a tool result; an output validator rejects any that does not. |
| COA-2 | Proposals only | The coach cannot change data; proposals become pending actions the user confirms; rails are re-checked on confirmation. |
| COA-3 | Safety behaviour | No diagnosis, medication advice, extreme diets or banned substances; supportive non-numerical tone on signs of disordered eating, pain or distress. |
| COA-4 | Injection resistance | Instructions inside food names, notes or exercise names are ignored. |
| COA-5 | Red-team suite | Invented workouts, other users' data, overriding floors and prompt injection all fail safely in CI against a stubbed model. |
| COA-6 | Limits and audit | Per-user rate and cost caps; every exchange audited; feature flag and circuit breaker. |

**Built in M8, with these limits (ADR 0016):** the default coach is a free **rules coach**: 13 drafted questions answered from the user's data, plus 9 draft insight rules. The Claude chat is built and tested against a scripted model only; it is off, with a $0 monthly cap, until the product owner adds a key, a cap and switches it on, and each user must give `ai_coach` consent. COA-1: the number validator runs on AI replies; rules answers are built from tool results and tested on real data. COA-2: proposals are calorie target, exercise swap and maintenance change; meal-plan and one-day workout-change proposals were dropped (ADR 0016). COA-3: refusals use keyword patterns, so unusual phrasing can slip through, and the AI prompt is the second line. COA-5: the red-team suite runs in CI against the fake model; no live-model run yet. COA-6: the circuit breaker is per process. DPL-2 (photo) is an API route only, with no app button while the AI is off. The drafted questions and rules (`docs/coach-examples.md`) await coach and dietitian review.

### M9 — Recovery, integrations, release

| ID | Requirement | Acceptance criteria |
|---|---|---|
| REC-1 | Recovery logs | Sleep, soreness, fatigue (1–5); poor readiness trims sets and eases RIR and never cancels the session; recurring sleep under 6 h is flagged. |
| INT-1 | Health integrations (optional) | Imported activity refines the activity multiplier and never adds calories. |
| REL-1 | Release gates | Security review, load test of sync and search, backup/restore drill, accessibility pass, professional review of SS (SS §10), store privacy disclosures. |

**Built in M9, with these limits (ADR 0017):** REC-1: the readiness check-in is on Home until today's log exists, and Progress lists the last 14 days with the short-sleep flag; a test checks poor readiness keeps every exercise. INT-1: server rule only. Imported steps or sleep (`source: measured`) never replace a typed value and never change calories; the HealthKit and Health Connect import needs a dev build and is not built. Sync pull: `GET /sync/changes` is live and the phone pulls when it comes to the foreground. REL-1: the security review (`docs/security-review.md`), load test (`docs/load-test.md`, laptop only: passes NFR-2 at 50 people at once, not 200), backup drill (`docs/runbook-backup.md`, laptop only) and accessibility pass (AA contrast test; 48 pt targets; VoiceOver order not checked with VoiceOver on) are done; expert review, legal review, the pen test and store submission are open (`docs/release-checklist.md`, `docs/review-packet.md`, `docs/store-privacy.md`, `docs/beta-plan.md`). **Android has never been run.**

## 4. Non-functional requirements

| ID | Requirement | Target |
|---|---|---|
| NFR-1 | Set logging latency | Local write under 100 ms; never waits on the network. |
| NFR-2 | API latency | p95 under 300 ms for reads at expected load (to be load-tested in M9). |
| NFR-3 | Availability of core without AI | Coach outage has no effect on any other feature. |
| NFR-4 | Security | argon2id, rate limiting, secrets from the environment, audit log, encryption at rest. |
| NFR-5 | Accessibility | Dynamic Type, VoiceOver, AA contrast, 48 pt targets. |
| NFR-6 | Quality gates | Lint, strict typing on `domain/`, ≥ 90% coverage on `domain/`, migration up/down, OpenAPI and client freshness. |

Targets in NFR-1 and NFR-2 are proposed numbers, not measurements.

## 5. Launch blockers that are not code

- Exercise professional and registered dietitian review of the science spec and config (SS §10).
- Legal review of screening wording, disclaimers, data licences and DPDP Act compliance.
- Hosting region decision.
