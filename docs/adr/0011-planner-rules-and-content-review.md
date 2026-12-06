# 0011 — Planner rules and content review

Status: accepted (M2) · Build plan §5.8, M2 · Science spec §4, §5

## Context
M2 needs an exercise library and a planner. No licensed exercise source has been chosen, the product spec (§5 categories, §8 equipment states) is not available, and nobody qualified has reviewed any content.

## Decision
- **Content** is original, kept as YAML in `apps/api/app/seed/` (112 exercises, one 4-week block) and loaded by `make seed`. Copying another database or the reference programme is not allowed.
- **Everything is `draft`.** Drafts are served only in `local` and `test`. In staging and production the library is empty and generation answers `409 library_unavailable` until a reviewer sets `review_status = reviewed`. The seed never changes that field.
- **No media.** There is none we are licensed to ship, so there is no media table yet.
- **Planner** is pure (`domain/planner.py`, `domain/generate.py`); numbers are in `science_defaults.yaml` under `training`. Safety rules are hard filters applied before preference: limitation exclusions, readiness gate for high-impact work, low intensity after a positive health check, beginner day cap, weekly-set and contact caps.
- **A BMI of 30 or more** (WHO obese) counts as the "high-impact joint-load flag" the science spec mentions without a threshold. Confirm.
- **A user's own exercises are never picked automatically**: they carry no contraindication data. The user can add them to a day.
- **Edits obey the same rules as generated plans.** A refused edit says why.
- **The curated library lives in the content file**, not the database; starting a block writes the user's own programme.
- **Six categories** are assumed: strength, hypertrophy, fat_loss, general_fitness, athletic, mobility.

## Consequences
- The build plan's 300–500 reviewed exercises are not met. Expert review of the content is a launch blocker.
- Where a user has no equipment and may not do high-impact work, some swaps are weak (for example seated arm drive in place of strides). A reviewer should look at the fallbacks.
- The acknowledgement route past the readiness gate is not offered: such users get low-impact variants.
