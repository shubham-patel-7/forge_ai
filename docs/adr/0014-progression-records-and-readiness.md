# 0014 — Progression, personal records and the readiness check

Status: accepted (M5) · Build plan §5.4 · Science spec §4, §6

## Context
M5 adds next-session recommendations, personal records, analytics and a light readiness check. The build plan names the strategies; it leaves open when recommendations are made, where readiness is stored and applied, and what counts as a record.

## Decision
1. **One pure engine** (`domain/progression.py`, `ENGINE_VERSION = progression-1`). Every number is in `science_defaults.yaml → progression`, graded, `reviewed_by: null`. Rules run in a fixed order and the first match wins:
   1. fewer than `min_sessions` usable sessions → `insufficient_data`;
   2. pain on the last session → `blocked_pain` (never an increase);
   3. next week is a planned deload → `change_sets` at `deload_volume_multiplier`;
   4. poor readiness and a falling trend → `deload_flag`;
   5. by logging modality: loaded lifts choose **linear** (beginner, main pattern, first `linear_weeks`), **RIR-based** (rep max ≤ `strength_rep_max` with RIR logged) or **double progression**; bodyweight and assisted reps; sprints (best time, stop on `quality_stop_drop_pct`); jumps (height, ground-contact cap by experience); zone 2 (duration steps to `zone2_max_s`); anything else is `hold / tracked_only`.
   An increase needs every working set completed at the top of the range (or on RIR target), and is capped by the `max_single_load_jump_pct` rail; a step that would break the rail becomes `add_reps`. `misses_before_reduce` misses in a row at the same load → `reduce` by `reduce_pct`. A property test checks: deterministic output, no increase after pain or missed sets, never beyond the rail.
2. **Made when a workout is completed, stored once.** `POST /workouts/{id}/complete` runs the engine for each performed exercise and writes `progression_history` (UQ per exercise session, so finishing twice changes nothing) and any new `personal_records`. The pre-workout view reads the newest stored row; with none the API answers `insufficient_data` with `id: null`. Rows are never recomputed in place (rule 6): a later engine version only affects later workouts.
3. **Reasons are templates.** Each row stores `reason_code` and `evidence` (name/value pairs); the text is generated from them on read. No free text, no LLM.
4. **Records.** e1RM (Epley with reps + RIR, high confidence only for 1–10 reps; low-confidence estimates are never stored), heaviest load, best time at a distance (lower wins), highest jump. Warm-ups never count. e1RM is always labelled `estimated` with its formula name and version (rule 8).
5. **Readiness lives in `recovery_logs`** (the ERD table) rather than a new `readiness_checks` table, so M9's recovery work extends it. M5 ships the three recovery routes. Readiness is today only (±1 day for timezones). Score: sleep under `readiness_poor_sleep_h`, sleep quality ≤ `readiness_poor_sleep_quality` or fatigue ≥ `readiness_poor_fatigue` → `poor`; soreness is stored but not scored.
6. **Poor readiness is applied on the server**, in both `GET /workouts/today` (with a flag) and `POST /workouts/start` (into the prescription snapshot): sets × (1 − `readiness_set_cut_pct`), minimum 1, and RIR target + `readiness_rir_ease`. It never cancels a session. Offline starts use the plan saved earlier and are not adjusted.
7. **Consistency** counts sessions done against the active plan's training days a week, only from the week the plan was activated (so a new plan does not start near 0%), capped at the plan per week.
8. **Default rest** when a plan gives none (exercises added mid-workout): heavy barbell or main compound `rest_heavy_s` (120), isolation `rest_accessory_s` (60), else `rest_moderate_s` (90).

## Not done in M5
- `reps_at_load` records, the "2-for-2" rule and plate/dumbbell inventory rounding.
- Readiness does not gate sprints: the science spec does not say how.
- All defaults await coach review (science spec §10).

## Consequences
History and records are reproducible from stored sets and the engine version. Changing a default changes only future recommendations.
