# 0013 — Equipment states, "not accessible today", and how the alternatives engine is tuned

Status: accepted (M4) · Extends ADR 0004 · Build plan §5.3 · Science spec §5

## Context
The product spec names five equipment availability states but is not in the repository; the ERD left the names open. The alternatives engine also needed rules ADR 0004 did not settle: how to judge "resistance adequacy" before we know anyone's working loads, and how to keep the score honest across very different kinds of exercise.

## Decision
1. **Five states, chosen by the product owner at the start of M4:**

   | State | Plans | Live workout swaps |
   |---|---|---|
   | `available` | used | used |
   | `limited` (light or narrow load range) | used | used; resistance adequacy × `limited_factor`, and said so |
   | `busy` (shared, often taken) | used | used |
   | `occasional` (some days only) | **not** relied on | used |
   | `unavailable` | not used | not used |

   "Not accessible today" is a separate per-day override (`user_equipment_state`, one row per item per local date), set from the workout's "Equipment unavailable" action. The alternatives request can also name missing equipment directly.

2. **Hard filters are the planner's own** (`planner.has_equipment`, `planner.blocked`) plus "skill no more than one step above your level", so a generated plan and a swap can never disagree about safety.

3. **Resistance adequacy uses a resistance ceiling per exercise** (`high | medium | low`). Default: high for free weights, machines and cables; medium for bands and bodyweight. The catalogue overrides it where that is wrong (pull-ups and band triceps pushdowns are high, a bodyweight squat is low). Adequacy = the candidate's ceiling ÷ the original's, for the person's level, from `adequacy_*` in the science defaults. Plate and dumbbell inventories are stored but not used yet.

4. **Pattern similarity includes loading profile and laterality** (free weight, machine, cable, band, bodyweight), as build plan §5.3 asks. Loading profile is ignored for sprints, jumps, throws, cardio and mobility, where it means nothing.

5. **Strength swaps must share muscles** (cosine ≥ `min_muscle_similarity`). Speed and cardio swaps are judged by purpose, so easy rowing → brisk walk and a sprint → high knees stay possible.

6. **Curated pairs** (`exercise_equivalencies`) hold the science spec §5 table. Until a reviewer signs a pair (`reviewed_by`, `reviewed_at`), it only lends its wording; the computed score sets the label. A signed pair outranks every computed one.

7. **Tuning is against a gold set**, `apps/api/tests/golden/alternatives_gold.yaml`: 108 cases, each with acceptable answers. The test requires ≥ 90% of cases to have one in the top 3, zero hard-filter breaks, and every row of the science spec §5 table to get its expected label. At acceptance: 107 of 108 (99%). The miss is a split squat with no dumbbells, where the engine prefers bilateral squats and the draft expected a step-up or lunge. **The gold set is a draft written by the project, not by a coach**; it records who reviewed it once someone does.

## Consequences
- Every weight, threshold, similarity pair and adequacy number is in `science_defaults.yaml`, grade C, unreviewed.
- New columns and tables: `exercises.resistance_ceiling`, the state check on `user_equipment`, `user_equipment_state`, `exercise_equivalencies` (migration 0005).
- The engine is pure (`app/domain/alternatives.py`); the endpoint only gathers context.
- When real working loads exist (M5), adequacy should compare load ranges, as ADR 0004 intended.
