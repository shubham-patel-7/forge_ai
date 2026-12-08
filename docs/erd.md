# FORGE AI — Entity Relationship Design

Status: **approved at the end of M0.** Section 2 and `weight_logs` are built (migration `0002`). Deltas made while building are listed in section 2a.

> **Unverified against the product spec.** The *FORGE AI Master Product Requirements* (§19 entity list) was not available when this was written. Entities are derived from `FORGE_AI_BUILD_PLAN.md` and `FORGE_AI_SCIENCE_SPEC.md`. Check section 9 of this file against spec §19 before approving.

## 1. Conventions (apply to every table unless stated)

| Topic | Rule |
|---|---|
| Primary key | `id uuid` (UUIDv7). Client-creatable for anything written offline (ADR 0002). |
| Timestamps | `created_at`, `updated_at` `timestamptz not null`. |
| Ownership | User-owned tables carry `user_id uuid not null → users.id on delete cascade`, indexed. All reads go through `get_owned_or_404`. |
| Soft delete | `deleted_at timestamptz null` only where marked **SD**. Unique indexes on SD tables are partial (`where deleted_at is null`). |
| Units | Metric only: `_kg`, `_cm`, `_m`, `_s`, `_kcal`, `_g`, `_ml`. Conversion happens at the edge. |
| Daily logs | Keyed by `local_date date` plus `timezone text` (IANA), never UTC date. |
| Calculated values | Carry `source` (`measured｜calculated｜estimated｜user_entered`), `formula_name`, `formula_version`. |
| Enums | Postgres `text` + `check` constraint (cheaper to migrate than native enums). |
| Licensing | Every food, exercise, media and curated programme row has `data_source_id not null`. |
| History | Rows marked **IMM** are never updated after insert (enforced in the repository layer and by tests). |

Legend in the constraint lists: **PK** primary key, **FK** foreign key, **UQ** unique, **IX** index, **CK** check, **SD** soft delete, **IMM** immutable.

---

## 2. Accounts, consent, audit, idempotency

```mermaid
erDiagram
    users ||--o{ refresh_tokens : has
    users ||--o{ consents : gives
    users ||--o{ audit_logs : generates
    users ||--o{ client_operations : submits
    users ||--o{ account_jobs : requests
    users ||--|| user_profiles : has
    users ||--|| user_preferences : has
    users ||--o{ safety_screenings : completes
    users ||--o{ user_limitations : declares
    users ||--o{ body_measurements : logs
    users ||--o{ assessment_snapshots : receives

    users {
        uuid id PK
        citext email UK
        text password_hash "argon2id"
        boolean email_verified
        text status "active|locked|pending_deletion"
        timestamptz deleted_at
    }
    refresh_tokens {
        uuid id PK
        uuid user_id FK
        uuid family_id "rotation chain"
        text token_hash UK
        uuid replaced_by_id FK
        timestamptz expires_at
        timestamptz revoked_at
        text device_label
    }
    consents {
        uuid id PK
        uuid user_id FK
        text purpose "terms|health_data|ai_coach|analytics|marketing"
        text document_version
        boolean granted
        timestamptz recorded_at
    }
    audit_logs {
        uuid id PK
        uuid user_id FK
        text action
        text resource_type
        uuid resource_id
        text request_id
        jsonb metadata "no health data"
    }
    client_operations {
        uuid id PK
        uuid user_id FK
        uuid client_op_id
        text op_type
        int response_status
        jsonb response_body
        timestamptz processed_at
    }
    account_jobs {
        uuid id PK
        uuid user_id FK
        text kind "export|delete"
        text status "queued|running|done|failed"
        text result_object_key
        timestamptz completed_at
    }
    user_profiles {
        uuid id PK
        uuid user_id FK
        date date_of_birth
        text sex_for_equations "male|female|average"
        numeric height_cm
        text experience_level "beginner|intermediate|advanced"
        int training_age_months
        text activity_level
        text primary_goal
        text diet_type
        text region
        text timezone
    }
    user_preferences {
        uuid id PK
        uuid user_id FK
        text unit_system "metric|imperial"
        text bmi_cutoff_set "who|asian|india"
        boolean day_type_targets_enabled
        boolean maintenance_auto_adjust
        boolean exercise_calories_added "always false by policy"
        boolean cycle_aware_mode
    }
    safety_screenings {
        uuid id PK
        uuid user_id FK
        text kind "parq|scoff|special_situation"
        text outcome_flag
        boolean acknowledged
        boolean clearance_confirmed
        text questionnaire_version
        timestamptz completed_at
    }
    user_limitations {
        uuid id PK
        uuid user_id FK
        text limitation_tag "shoulder|knee|low_back|wrist|elbow|ankle|achilles|hamstring|high_impact"
        boolean active
    }
    body_measurements {
        uuid id PK
        uuid user_id FK
        date local_date
        text timezone
        text metric "waist_cm|neck_cm|hip_cm|body_fat_pct|..."
        numeric value
        text source
    }
    assessment_snapshots {
        uuid id PK
        uuid user_id FK
        text metric "bmi|bmr|tdee|whtr|body_fat_pct|fat_mass_kg|lean_mass_kg"
        numeric value
        text source
        text formula_name
        text formula_version
        jsonb inputs
    }
```

| Table | Constraints and notes |
|---|---|
| `users` | UQ `email` (citext, partial where `deleted_at is null`). **SD**. CK `status` in set. Deletion job hard-deletes after grace period (DPDP). |
| `refresh_tokens` | UQ `token_hash`. IX `(user_id, family_id)`. Reuse of a rotated token revokes the whole `family_id`. Only the hash is stored. |
| `consents` | **IMM** append-only; latest row per `(user_id, purpose)` wins. IX `(user_id, purpose, recorded_at desc)`. |
| `audit_logs` | **IMM**. IX `(user_id, created_at desc)`. `user_id` set null on account deletion; `metadata` must not contain health data (lint + review rule). |
| `client_operations` | UQ `(user_id, client_op_id)`. Stores the first response so a duplicate returns the same result (rule 5). Pruned after 30 days by a worker. |
| `account_jobs` | IX `(user_id, kind, created_at desc)`. Partial UQ `(user_id, kind) where status in ('queued','running')`. |
| `user_profiles` | UQ `user_id`. CK age ≥ 18 is enforced in the service at registration **and** by CK `date_of_birth <= created_at::date - interval '18 years'`. CK `height_cm between 100 and 250`. |
| `user_preferences` | UQ `user_id`. `exercise_calories_added` exists to make the no-double-counting policy explicit (ADR 0005). |
| `safety_screenings` | **IMM**; newest row per `(user_id, kind)` is current. Stores **outcome flag and acknowledgement only, never answers** (science spec 2.1). `outcome_flag` values: `clear`, `parq_positive`, `ed_positive`, `pregnancy_postpartum`, `diabetes_medicated`, `kidney_disease`, `cardiac_or_hypertension`, `recent_surgery_injury`. |
| `user_limitations` | UQ `(user_id, limitation_tag)`. Tags match `exercises.contraindication_tags` vocabulary. |
| `body_measurements` | UQ `(user_id, local_date, metric)`. CK `source in ('measured','user_entered','estimated')`. |
| `assessment_snapshots` | **IMM**. IX `(user_id, metric, created_at desc)`. `inputs` records what the formula used so a value can be reproduced. |

### 2a. Deltas made in M1

| Table | Delta | Why |
|---|---|---|
| `user_profiles` | Row is created at registration with `date_of_birth` and `timezone`; every other column is nullable until onboarding; new `onboarding_completed_at`; new `training_days_per_week`, `session_duration_min` (in the approved API, missing from the diagram). | Date of birth is needed for the age gate before a profile exists. |
| `user_profiles` | The adult check allows one day of slack: `date_of_birth <= (created_at at UTC)::date + 1 - 18 years`. The service applies the exact rule on the user's local date. | A user ahead of UTC can turn 18 before the UTC date changes. |
| `user_preferences` | New `bmr_equation`; check `exercise_calories_added = false`. | Equation choice (build plan §1 #7); the policy is enforced by the database too. |
| `safety_screenings` | New `submission_id`. The current state of a kind is every row of its newest submission. Clearance is a new row, never an update. | Several special situations per submission; history stays immutable. |
| `users` | `deleted_at` is set when deletion is requested; the purge job hard-deletes after the grace period. | ADR 0009. |
| `client_operations` | Created in M3 (migration 0004). | Nothing in M1 needed it: M1 writes are upserts keyed by natural keys. |
| `weight_logs` | Created in M1 (section 6) with `trend_weight_kg` null. | Body weight is an input to the M1 assessment. |

---

## 3. Reference data: sources, science config, exercises, equipment

```mermaid
erDiagram
    data_sources ||--o{ exercises : licenses
    data_sources ||--o{ exercise_media : licenses
    data_sources ||--o{ food_items : licenses
    exercises ||--o{ exercise_muscles : activates
    muscles ||--o{ exercise_muscles : in
    exercises ||--o{ exercise_patterns : classified
    movement_patterns ||--o{ exercise_patterns : in
    exercises ||--o{ exercise_equipment : needs
    equipment ||--o{ exercise_equipment : in
    exercises ||--o{ exercise_media : shows
    exercises ||--o{ exercise_relations : from
    exercises ||--o{ exercise_equivalencies : original
    users ||--o{ exercise_favourites : marks
    exercises ||--o{ exercise_favourites : marked
    users ||--o{ user_equipment : owns
    equipment ||--o{ user_equipment : in
    users ||--o{ user_equipment_state : overrides

    data_sources {
        uuid id PK
        text name UK
        text licence
        text licence_url
        text attribution_text
        boolean share_alike
        text reviewed_by
        date reviewed_at
    }
    science_config {
        uuid id PK
        text key
        int version
        jsonb value
        text unit
        text evidence_grade "A|B|C"
        text source
        text reviewed_by
        date reviewed_at
        boolean is_safety_rail
    }
    exercises {
        uuid id PK
        uuid owner_user_id FK "null = master"
        uuid canonical_id FK
        uuid data_source_id FK
        text name
        text slug
        text logging_modality
        text laterality "bilateral|unilateral"
        text loading_type
        text impact_level "low|high"
        int stability_demand "1-5"
        int skill_demand "1-5"
        int difficulty_level "1-3"
        boolean beginner_suitable
        text_array joint_stress_tags
        text_array contraindication_tags
        text_array objective_tags "strength|hypertrophy|endurance|power"
        int default_rep_min
        int default_rep_max
        jsonb coaching "cues max 3, mistakes, setup, bracing"
        text review_status "draft|reviewed"
        timestamptz deleted_at
    }
    muscles {
        uuid id PK
        text slug UK
        text name
        text muscle_group
    }
    exercise_muscles {
        uuid exercise_id FK
        uuid muscle_id FK
        numeric activation "0-1"
        text role "primary|secondary"
    }
    movement_patterns {
        uuid id PK
        text slug UK
        text plane
    }
    exercise_patterns {
        uuid exercise_id FK
        uuid pattern_id FK
        boolean is_primary
    }
    equipment {
        uuid id PK
        text slug UK
        text name
        text category
        jsonb load_profile "min, max, increment kg"
    }
    exercise_equipment {
        uuid exercise_id FK
        uuid equipment_id FK
        int option_group "OR within group, AND across"
    }
    exercise_media {
        uuid id PK
        uuid exercise_id FK
        uuid data_source_id FK
        text kind "image|video"
        text object_key
    }
    exercise_relations {
        uuid from_exercise_id FK
        uuid to_exercise_id FK
        text relation "regression|progression"
    }
    exercise_equivalencies {
        uuid id PK
        uuid original_exercise_id FK
        uuid alternative_exercise_id FK
        text fidelity "close|partial|loose"
        text_array differences
        text reviewed_by
        date reviewed_at
    }
    exercise_favourites {
        uuid user_id FK
        uuid exercise_id FK
        text sentiment "favourite|dislike"
    }
    user_equipment {
        uuid id PK
        uuid user_id FK
        uuid equipment_id FK
        text state "5 states from spec §8"
        jsonb inventory "plates, dumbbell pairs"
    }
    user_equipment_state {
        uuid id PK
        uuid user_id FK
        uuid equipment_id FK
        uuid workout_session_id FK
        text state "not_accessible_today"
        date local_date
    }
```

| Table | Constraints and notes |
|---|---|
| `data_sources` | UQ `name`. A row must exist, with licence and attribution, **before** any import (rule 11). |
| `science_config` | UQ `(key, version)`. Mirror of `domain/science_defaults.yaml` for values an admin may tune; YAML is the source of truth at boot. CK `evidence_grade in ('A','B','C')`. Rows with `is_safety_rail` cannot be changed through any API (rule 10, 13). |
| `exercises` | **SD**. Partial UQ `slug where owner_user_id is null`; partial UQ `(owner_user_id, lower(name))` for custom ones. `canonical_id → exercises.id` links a custom record to a master one to prevent duplicates. CK `logging_modality in ('load_reps','bodyweight_reps','assisted_reps','timed','distance_time','jump','throw','cardio_zone','mobility','free_activity')`. GIN IX on `name` (pg_trgm), GIN on tag arrays. Master rows need `review_status='reviewed'` to appear in search. |
| `muscles`, `movement_patterns`, `equipment` | Master lists. UQ `slug`. Seeded by script, original wording only. |
| `exercise_muscles` | PK `(exercise_id, muscle_id)`. CK `activation > 0 and activation <= 1`; primary = 1.0, secondary 0.3–0.6. This is the muscle activation vector used for cosine similarity. |
| `exercise_patterns` | PK `(exercise_id, pattern_id)`. Partial UQ `(exercise_id) where is_primary`. |
| `exercise_equipment` | PK `(exercise_id, equipment_id, option_group)`. No rows = no equipment needed. |
| `exercise_media` | `data_source_id not null`: no media without a licence. |
| `exercise_relations` | PK `(from_exercise_id, to_exercise_id, relation)`. CK from ≠ to. |
| `exercise_equivalencies` | UQ `(original_exercise_id, alternative_exercise_id)`. CK original ≠ alternative. `reviewed_by` not null: only expert-reviewed pairs live here and they outrank computed scores. |
| `exercise_favourites` | PK `(user_id, exercise_id)`. |
| `user_equipment` | UQ `(user_id, equipment_id)`. State vocabulary to be confirmed against spec §8 (open question). |
| `user_equipment_state` | Per-day or per-session override. UQ `(user_id, equipment_id, local_date)`. |

---

## 4. Programmes (blocks → weeks → days → slots)

```mermaid
erDiagram
    users ||--o{ training_programs : owns
    data_sources ||--o{ training_programs : licenses
    training_programs ||--o{ program_versions : versioned
    program_versions ||--o{ program_weeks : contains
    program_weeks ||--o{ program_days : contains
    program_days ||--o{ template_slots : contains
    template_slots ||--o{ program_day_exercises : resolved_to
    exercises ||--o{ program_day_exercises : chosen

    training_programs {
        uuid id PK
        uuid user_id FK "null = curated library"
        uuid data_source_id FK
        uuid library_program_id FK "started from"
        uuid current_version_id FK
        text name
        text category "six categories, spec §5"
        text status "draft|active|archived"
        timestamptz deleted_at
    }
    program_versions {
        uuid id PK
        uuid program_id FK
        int version_number
        text created_by "user|planner|coach_proposal"
        text planner_version
        jsonb generation_inputs
    }
    program_weeks {
        uuid id PK
        uuid program_version_id FK
        int week_number
        text phase_name
        numeric volume_multiplier
        text intensity_band
        text focus
        boolean is_planned_deload
        text notes
    }
    program_days {
        uuid id PK
        uuid program_week_id FK
        int day_index "0-6"
        text intensity_tag "heavy|moderate|easy|play|rest"
        text title
        boolean optional
        int estimated_duration_min
    }
    template_slots {
        uuid id PK
        uuid program_day_id FK
        int position
        text intent
        text category "speed_power|strength|accessory|conditioning|mobility|free_activity"
        text_array allowed_pattern_slugs
        text logging_modality
        jsonb prescription "sets, reps or distance, rest_s, rir_target"
        boolean quality_over_fatigue
    }
    program_day_exercises {
        uuid id PK
        uuid template_slot_id FK
        uuid exercise_id FK
        text resolution_reason
        boolean is_fallback
    }
```

| Table | Constraints and notes |
|---|---|
| `training_programs` | **SD**. Library rows have `user_id null` and `data_source_id not null` (original or licensed only, rule 15). Partial UQ `(user_id) where status='active'`: one active programme per user. |
| `program_versions` | **IMM** together with all children. UQ `(program_id, version_number)`. Editing creates a new version and repoints `current_version_id` (rule 6). |
| `program_weeks` | UQ `(program_version_id, week_number)`. CK `volume_multiplier between 0.3 and 1.5`. Planned deload: `is_planned_deload` with multiplier from config (default 0.7). |
| `program_days` | UQ `(program_week_id, day_index)`. CK `intensity_tag` in set. A `rest` day is a row, not a gap. |
| `template_slots` | UQ `(program_day_id, position)`. CK: when `quality_over_fatigue` then `prescription` has no `rir_target` and no failure flag (rule 14). `prescription` validated by a Pydantic discriminated union on `logging_modality`. |
| `program_day_exercises` | UQ `(template_slot_id)`. The per-user resolution of a slot; `is_fallback` + `resolution_reason` explain equipment-driven swaps. |

### 4a. Deltas made in M2 (sections 3 and 4)

| Table | Delta | Why |
|---|---|---|
| `exercises` | New `heavy_barbell`, `preference_order`. | RIR rail for heavy lifts; planner order. |
| `exercise_media`, `science_config` | Not created. | No licensed media; YAML is the source of truth. `exercise_equivalencies` and `user_equipment_state` arrived in M4 (§4c). |
| `user_equipment` | Primary key `(user_id, equipment_id)`. | |
| `training_programs` | No `data_source_id`, `library_program_id` or `current_version_id`; new `library_key`, `activated_on`. `user_id` is not null. | The library lives in the content file; current version is the highest number; `today` needs the start date. |

---

### 4b. Deltas made in M3 (section 5)

| Table | Delta | Why |
|---|---|---|
| `workout_sessions` | New `title`. The one-live-session index is `uq_workout_sessions_one_live`. A session untouched for 24 h is set to `abandoned` when another starts. | ADR 0012. |
| `exercise_sessions` | UQ `(workout_session_id, position)` is deferrable, initially deferred. New `skipped`, `quality_over_fatigue`, `rir_floor`. Still no `done` column. | A reorder swaps positions inside one transaction. The snapshot keeps the rules that applied then. |
| `set_logs` | New `user_id` (authorisation), `deleted_at` (tombstone), `server_received_at`. UQ `(exercise_session_id, set_index)` applies to live rows only. | A late older edit must not undo a delete. |
| `client_operations` | `(id, user_id, client_op_id, op_type, result, reason, created_at)`, UQ `(user_id, client_op_id)`. Pruned after 30 days by `prune_client_operations`. | Idempotent writes (rule 5). |
| `working_set_logs` (view) | Live set rows of type working, drop or failure. | One definition of "counts towards volume" (warm-ups excluded). |

### 4c. Deltas made in M4 (section 3)

| Table | Delta | Why |
|---|---|---|
| `user_equipment` | Check on `state`: `available`, `limited`, `busy`, `occasional`, `unavailable`. | ADR 0013 answers open question 2. |
| `user_equipment_state` | `(id, user_id, equipment_id, local_date, workout_session_id, created_at, updated_at)`, UQ `(user_id, equipment_id, local_date)`. No `state` column: a row means "not accessible that day". | "Not accessible today". |
| `exercise_equivalencies` | As drawn, plus `data_source_id` (required) and timestamps; UQ `(original_exercise_id, alternative_exercise_id)`; `reviewed_by` and `reviewed_at` set together. Seeded with the science spec §5 table, unreviewed. | Rule 11; reviewed pairs outrank computed ones. |
| `exercises` | New `resistance_ceiling` (`high`, `medium`, `low`, or null = judged from equipment). | Resistance adequacy (ADR 0013). |

### 4d. Deltas made in M5 (section 5, ADR 0014)

| Table | Delta | Why |
|---|---|---|
| `progression_history` | Adds `exercise_session_id` (UQ: one recommendation per performed exercise), `new_sets`, `new_duration_s`, `method`, `engine_version`; `evidence` is a list of `{name, value}`. | Finishing twice is harmless; every row says which engine made it. |
| `personal_records` | Adds `exercise_session_id`, `set_log_id` (UQ with `record_type`), `distance_m` (best time per distance), `achieved_on`. | A record points at the set that made it. |
| `recovery_logs` | Built now (was M9) and used for the readiness check; `source in ('user_entered','measured')`. No separate `readiness_checks` table. | One daily log for M5 and M9. |

### 4e. Deltas made in M6 + M7 (sections 6 and 7, ADR 0015)

| Table | Delta | Why |
|---|---|---|
| `barcode_products` | **New.** Open Food Facts products by `barcode` (UQ), with nutrients, `serving_g`, `fetched_at` and `data_source_id` (ODbL, share-alike). | ODbL rows stay separable (ADR 0007). |
| `food_logs` | Adds `barcode_product_id` (a log points at a food, a recipe or a barcode product) and `serving_label` (frozen with the nutrient snapshot). | History does not change when a food does. |
| `food_items` | Adds `yield_formula`, `diet_class` (`vegan`, `vegetarian`, `egg`, `meat`, `fish`; null = not plannable), `restriction_tags`, `planner_roles`, `cost_level` (1–3), `prep_minutes`, `plan_by_serving`. Trigram index on `name`; a user's custom food names are unique while not deleted. | Raw/cooked yields and the planner's hard filters. |
| `food_servings` | Adds `is_draft`. | Household measures await dietitian review. |
| `nutrition_goals` | Adds `surplus_pct`, `day_type_targets`; one `active` goal per user (partial UQ). | Gain goals and the day-type switch. |
| `calorie_target_history` | Adds `maintenance_kcal`, `maintenance_source` (`formula` or `observed`); check that 4P + 4C + 9F reconcile within 2% or 5 kcal. | Every target says what it was built on. |
| `maintenance_estimates` | Adds `base_maintenance_kcal`; status adds `no_change` (a change under the noise threshold). | The figure the proposal was compared with. |
| `diet_plans` | Adds `day_targets` (the targets each day was solved for). | Plans are checked against what they were built for. |
| `user_preferences` | `maintenance_auto_adjust` is used (default off). | Spec §7: never change targets silently. |

## 5. Live workouts and progression

```mermaid
erDiagram
    users ||--o{ workout_sessions : performs
    program_days ||--o{ workout_sessions : planned_by
    workout_sessions ||--o{ exercise_sessions : contains
    exercises ||--o{ exercise_sessions : planned
    exercises ||--o{ exercise_sessions : performed
    exercise_sessions ||--o{ set_logs : contains
    users ||--o{ progression_history : receives
    users ||--o{ personal_records : achieves
    users ||--o{ recovery_logs : logs

    workout_sessions {
        uuid id PK "client-generated"
        uuid user_id FK
        uuid program_day_id FK
        uuid program_version_id FK
        text status "active|paused|completed|abandoned"
        text intensity_tag
        jsonb week_modifiers_snapshot
        date local_date
        text timezone
        timestamptz started_at
        timestamptz completed_at
        int active_duration_s
        text notes
    }
    exercise_sessions {
        uuid id PK "client-generated"
        uuid workout_session_id FK
        uuid user_id FK
        uuid planned_exercise_id FK
        uuid performed_exercise_id FK
        uuid template_slot_id FK
        int position
        text logging_modality
        jsonb prescription_snapshot
        text substitution_reason
        boolean pain_flag
        boolean skipped
    }
    set_logs {
        uuid id PK "client-generated"
        uuid exercise_session_id FK
        uuid user_id FK
        int set_index
        text set_type "warmup|working|drop|failure"
        text status "pending|completed|skipped"
        int reps
        numeric load_kg
        int duration_s
        numeric distance_m
        numeric rir
        numeric rpe
        jsonb metrics "per-modality, validated"
        boolean pain_flag
        text notes
        timestamptz client_updated_at
        timestamptz server_received_at
    }
    progression_history {
        uuid id PK
        uuid user_id FK
        uuid exercise_id FK
        uuid exercise_session_id FK
        text action
        numeric new_load_kg
        int new_reps
        text reason_code
        jsonb evidence
        text confidence
        text method
        text engine_version
    }
    personal_records {
        uuid id PK
        uuid user_id FK
        uuid exercise_id FK
        uuid set_log_id FK
        text record_type "e1rm|load|reps_at_load|time_at_distance|jump_height"
        numeric value
        text formula_name
        text formula_version
        text confidence
    }
    recovery_logs {
        uuid id PK
        uuid user_id FK
        date local_date
        text timezone
        numeric sleep_hours
        int sleep_quality "1-5"
        int soreness "1-5"
        int fatigue "1-5"
        text source
    }
```

| Table | Constraints and notes |
|---|---|
| `workout_sessions` | Partial UQ `(user_id) where status in ('active','paused')`: one active session per user; second start returns `409` with the existing one. IX `(user_id, local_date desc)`. `program_version_id` and `week_modifiers_snapshot` freeze what was prescribed. |
| `exercise_sessions` | UQ `(workout_session_id, position)`. `planned_exercise_id` is never overwritten; a swap sets `performed_exercise_id` + `substitution_reason` (rule 6). **No `done` column**: done is derived from sets (rule 7). `prescription_snapshot` **IMM** after start. |
| `set_logs` | UQ `(exercise_session_id, set_index)`. CK `set_type` and `status` in sets. CK `rir between 0 and 10`, `load_kg >= 0`, `reps >= 0`. CK: `set_type='warmup'` rows are excluded from every volume, PR, e1RM and progression query through a shared view `working_set_logs`. Last-writer-wins on `client_updated_at`, tie-break `server_received_at`. `metrics` shape per modality: `distance_time {effort_pct, time_s}`, `jump {contacts, height_cm, box_height_cm}`, `throw {implement_kg, distance_m}`, `cardio_zone {zone, avg_hr, distance_m}`, `assisted_reps {assist_kg}`, `free_activity {rpe, activity}`. |
| `progression_history` | **IMM**. IX `(user_id, exercise_id, created_at desc)`. `action in ('increase','hold','reduce','add_reps','change_sets','deload_flag','blocked_pain','insufficient_data')`. Human text is generated from `reason_code` + `evidence`, never stored free text from an LLM. |
| `personal_records` | IX `(user_id, exercise_id, record_type)`. e1RM rows only for 1–10 reps; `confidence='low'` otherwise is not stored as a PR. |
| `recovery_logs` | UQ `(user_id, local_date)`. CK scores 1–5, `sleep_hours between 0 and 24`. |

---

## 6. Nutrition targets, weight, maintenance

```mermaid
erDiagram
    users ||--o{ nutrition_goals : sets
    nutrition_goals ||--o{ calorie_target_history : produces
    nutrition_goals ||--o{ day_type_macro_targets : splits
    nutrition_goals ||--o{ habit_targets : carries
    users ||--o{ habit_logs : logs
    users ||--o{ weight_logs : logs
    users ||--o{ nutrition_days : closes
    users ||--o{ maintenance_estimates : receives

    nutrition_goals {
        uuid id PK
        uuid user_id FK
        text goal_type "fat_loss|maintenance|muscle_gain|recomp|performance"
        text deficit_input_kind "rate_pct|kcal_per_day"
        numeric deficit_input_value
        numeric effective_rate_pct_per_week
        boolean clamped_by_rail
        text clamp_reason
        numeric goal_weight_kg
        date starts_on
        date ended_on
        text status "active|ended"
    }
    calorie_target_history {
        uuid id PK
        uuid user_id FK
        uuid nutrition_goal_id FK
        numeric calories_kcal
        numeric protein_g
        numeric fat_g
        numeric carbs_g
        numeric fibre_g
        text protein_basis "body_weight|lean_mass|goal_weight"
        text source
        text formula_name
        text formula_version
        text change_reason
        date effective_from
    }
    day_type_macro_targets {
        uuid id PK
        uuid calorie_target_id FK
        text day_type "heavy|moderate|easy|play|rest"
        numeric calories_kcal
        numeric protein_g
        numeric fat_g
        numeric carbs_g
    }
    habit_targets {
        uuid id PK
        uuid user_id FK
        uuid nutrition_goal_id FK
        text habit "steps|sleep_hours"
        numeric target_min
        numeric target_max
    }
    habit_logs {
        uuid id PK
        uuid user_id FK
        date local_date
        text habit
        numeric value
        text source
    }
    weight_logs {
        uuid id PK
        uuid user_id FK
        date local_date
        text timezone
        numeric weight_kg
        numeric trend_weight_kg
        text trend_formula_version
        text source
        text day_flag "none|travel|illness"
    }
    nutrition_days {
        uuid id PK
        uuid user_id FK
        date local_date
        text timezone
        boolean complete_logged_day
        text day_type
        text cycle_phase
        boolean excluded_from_maintenance
    }
    maintenance_estimates {
        uuid id PK
        uuid user_id FK
        text status "insufficient_data|proposed|approved|ignored|auto_applied"
        text insufficient_reason
        numeric observed_tdee_kcal
        numeric formula_tdee_kcal
        numeric blended_tdee_kcal
        numeric blend_weight
        numeric proposed_change_pct
        date window_start
        date window_end
        jsonb data_quality
        text engine_version
        timestamptz decided_at
    }
```

| Table | Constraints and notes |
|---|---|
| `nutrition_goals` | Partial UQ `(user_id) where status='active'`. Service refuses `fat_loss` when the ED flag is set or BMI < 18.5, and refuses auto targets for special-situation flags (science spec 2.1). `clamped_by_rail` + `clamp_reason` record that the user was told. |
| `calorie_target_history` | **IMM**. IX `(user_id, effective_from desc)`. CK macro reconciliation: `abs(protein_g*4 + carbs_g*4 + fat_g*9 - calories_kcal) <= greatest(5, 0.02*calories_kcal)`. `source` is always `calculated` or `user_entered`. |
| `day_type_macro_targets` | UQ `(calorie_target_id, day_type)`. Protein and fat equal across day types; weekly average reconciles within 1% (golden test). |
| `habit_targets` | UQ `(nutrition_goal_id, habit)`. Shown as adherence, never pass/fail. |
| `habit_logs` | UQ `(user_id, local_date, habit)`. |
| `weight_logs` | UQ `(user_id, local_date)`. CK `weight_kg between 25 and 400`. `trend_weight_kg` is derived (`source` stays `measured`/`user_entered` for the raw value). |
| `nutrition_days` | UQ `(user_id, local_date)`. `complete_logged_day` is the science spec section 7 flag; only complete days count for maintenance. |
| `maintenance_estimates` | **IMM** apart from `status`/`decided_at`. Always an estimate; `data_quality` holds complete-day share, weigh-ins per week, excluded days. |

---

## 7. Foods, logging, diet plans

```mermaid
erDiagram
    data_sources ||--o{ food_items : licenses
    food_items ||--o{ food_servings : has
    food_items ||--o{ food_logs : logged
    users ||--o{ food_logs : logs
    users ||--o{ recipes : creates
    recipes ||--o{ recipe_ingredients : has
    food_items ||--o{ recipe_ingredients : used
    users ||--o{ saved_meals : saves
    saved_meals ||--o{ saved_meal_items : has
    users ||--o{ diet_plans : receives
    diet_plans ||--o{ diet_plan_meals : has
    diet_plan_meals ||--o{ diet_plan_items : has
    food_items ||--o{ diet_plan_items : used

    food_items {
        uuid id PK
        uuid owner_user_id FK "null = canonical"
        uuid canonical_id FK
        uuid data_source_id FK
        text external_id
        text name
        text brand
        text barcode
        text state "raw|cooked|as_sold"
        uuid raw_counterpart_id FK
        numeric yield_factor
        numeric energy_kcal_100g
        numeric protein_g_100g
        numeric fat_g_100g
        numeric carbs_g_100g
        numeric fibre_g_100g
        jsonb nutrients_100g "sugars, sat fat, sodium, micros"
        text_array allergen_tags
        text_array diet_tags
        text region
        boolean energy_mismatch_flag
        text review_status
        timestamptz deleted_at
    }
    food_servings {
        uuid id PK
        uuid food_item_id FK
        text label "roti, katori, cup, piece"
        numeric grams
        boolean is_default
    }
    food_logs {
        uuid id PK "client-generated"
        uuid user_id FK
        uuid food_item_id FK
        uuid recipe_id FK
        uuid serving_id FK
        date local_date
        text timezone
        text meal_slot
        numeric quantity_g
        numeric serving_count
        jsonb nutrient_snapshot
        text entry_method "search|barcode|photo_confirmed|saved_meal|plan"
        timestamptz deleted_at
    }
    recipes {
        uuid id PK
        uuid user_id FK
        text name
        numeric cooked_weight_g
        int servings
        timestamptz deleted_at
    }
    recipe_ingredients {
        uuid id PK
        uuid recipe_id FK
        uuid food_item_id FK
        numeric quantity_g
    }
    saved_meals {
        uuid id PK
        uuid user_id FK
        text name
    }
    saved_meal_items {
        uuid id PK
        uuid saved_meal_id FK
        uuid food_item_id FK
        numeric quantity_g
    }
    diet_plans {
        uuid id PK
        uuid user_id FK
        uuid calorie_target_id FK
        date week_start
        jsonb constraints "diet type, allergens, budget, region"
        text generator_version
        text status "proposed|active|archived"
    }
    diet_plan_meals {
        uuid id PK
        uuid diet_plan_id FK
        int day_index
        text meal_slot
    }
    diet_plan_items {
        uuid id PK
        uuid diet_plan_meal_id FK
        uuid food_item_id FK
        uuid serving_id FK
        numeric quantity_g
    }
```

| Table | Constraints and notes |
|---|---|
| `food_items` | **SD**. `data_source_id not null`. UQ `(data_source_id, external_id)`. IX `barcode`; GIN trigram on `name`. Nutrients **per 100 g** only. Raw and cooked are separate rows linked by `raw_counterpart_id` + `yield_factor`. `energy_mismatch_flag` set when stated energy differs from Atwater by more than the configured %; value is flagged, never silently corrected. User foods have `owner_user_id` and stay in that user's namespace. |
| `food_servings` | UQ `(food_item_id, label)`. CK `grams > 0`. |
| `food_logs` | **SD**. Client UUID + `client_op_id` make duplicates harmless. CK exactly one of `food_item_id`, `recipe_id`. `quantity_g > 0`. `nutrient_snapshot` freezes nutrients at log time so later food edits do not rewrite history. IX `(user_id, local_date)`. `photo_confirmed` is the only photo path: nothing is logged without user confirmation. |
| `recipes`, `recipe_ingredients` | Nutrients are computed from ingredients in code; no nutrient columns to hand-edit. |
| `saved_meals`, `saved_meal_items` | User-owned shortcuts. |
| `diet_plans` → `diet_plan_meals` → `diet_plan_items` | Totals are computed from `food_items`; no nutrient columns here. Allergen and diet-type filters are enforced by the generator and re-checked by a DB-level test. Shopping list is derived, not stored. |

---

## 8. Coach

```mermaid
erDiagram
    users ||--o{ coach_conversations : has
    coach_conversations ||--o{ coach_messages : contains
    users ||--o{ pending_actions : reviews
    coach_messages ||--o{ pending_actions : proposes
    users ||--o{ recommendation_audit_logs : audited

    coach_conversations {
        uuid id PK
        uuid user_id FK
        text title
        timestamptz updated_at
    }
    coach_messages {
        uuid id PK
        uuid conversation_id FK
        uuid user_id FK
        text role "user|assistant"
        text content
        jsonb cards "tool results shown with the reply"
        text mode "rules|llm"
        text model
        int input_tokens
        int output_tokens
        numeric cost_usd
    }
    pending_actions {
        uuid id PK
        uuid user_id FK
        uuid coach_message_id FK
        text action_type "calorie_target|exercise_swap|maintenance_adjust"
        text summary
        jsonb payload
        text status "pending|confirmed|declined|expired|failed"
        jsonb result
        timestamptz decided_at
        timestamptz expires_at
    }
    recommendation_audit_logs {
        uuid id PK
        uuid user_id FK
        text origin "coach|progression|maintenance|planner|diet"
        text kind "chat|refusal|validator_fallback|llm_unavailable|proposal|confirm|decline"
        text model_or_engine_version
        jsonb inputs_ref
        jsonb output
        jsonb validator_result
    }
```

| Table | Constraints and notes |
|---|---|
| `coach_conversations`, `coach_messages` | Deleting a conversation is a **hard delete** (built in M8; was planned as SD). No app-level encryption of message text (ADR 0016). |
| `pending_actions` | The only way the coach (or any engine) changes user data: a row here that the **user** confirms. Payload is re-validated against safety rails at confirmation time, not only at proposal time. |
| `recommendation_audit_logs` | **IMM**. `validator_result` records the number-check of coach output against tool results. Hashes and versions only, never message text. `user_id` is set to null when the account is deleted. |

### 8a. Added in M9 (ADR 0017)

| Table | Columns and notes |
|---|---|
| `sync_changes` | **New, append-only.** `id` (uuid7, the feed cursor), `user_id` FK, `resource` (check: `workout_session`, `food_log`, `weight_log`, `recovery_log`), `resource_id` (null for a whole-day change), `local_date`, `created_at`. Index (`user_id`, `id`). References only, never row copies. Written in the same transaction as the change. Owned: in the export and deleted with the account. |
| `habit_logs` | No schema change. An import (`source = measured`) never overwrites a `user_entered` row for the same day. |

---

## 9. Checklist against the build plan and science spec

| Required by | Item | Where |
|---|---|---|
| M0 additions | `data_sources`, `consents`, `client_operations`, `exercise_muscles`, `exercise_patterns`, `user_equipment_state`, session snapshots, `refresh_tokens`, `audit_logs`, `program_weeks`, `template_slots`, `habit_targets`, `day_type_macro_targets` | §2–§6 |
| Science 2.1 | Screening outcome flags, no answer details | `safety_screenings` |
| Science 2.3 | Pain flag on set and exercise | `set_logs.pain_flag`, `exercise_sessions.pain_flag` |
| Science 4 | `set_type`, RIR per working set | `set_logs` |
| Science 5 | Activation vector, joint-stress and contraindication tags, modality, impact, skill | `exercises`, `exercise_muscles` |
| Science 7 | Complete-logged-day flag, travel/illness flags, cycle mode | `nutrition_days`, `weight_logs.day_flag` |
| Science "how to use" 1 | Evidence-graded config | `science_config` + YAML |
| Rule 6 | Immutable versions, planned vs performed IDs | §4, §5 |
| Rule 7 | No stored "done" toggle | `exercise_sessions` |
| Rule 8 | `source` + formula version | `assessment_snapshots`, `calorie_target_history`, `personal_records` |
| Rule 9 | Local date + timezone | every daily table |

**Analytics** has no tables of its own in M0: strength, volume and consistency are queries over `set_logs` and `workout_sessions`. A materialised summary is an optimisation to decide in M5 with real data.

## 10. Open questions for the product owner

1. Spec §19 entity list: anything named there that is missing here?
2. ~~Spec §8 "five equipment states": exact names?~~ Chosen in M4: ADR 0013.
3. Spec §5 "six programme categories": exact names?
4. Spec §3 onboarding fields: any field not covered by `user_profiles` / `user_preferences`?
5. ~~Should `coach_messages.content` and workout/food `notes` be app-level encrypted?~~ No: ADR 0016 (encryption at rest is an infrastructure matter).
