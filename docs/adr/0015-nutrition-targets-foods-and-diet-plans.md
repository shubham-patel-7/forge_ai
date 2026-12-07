# 0015 — Nutrition targets, maintenance, foods and diet plans

Status: accepted (M6 + M7, built together) · Build plan §5.5–5.6 · Science spec §6, §7

## Context
M6 (targets, weight, adaptive maintenance) and M7 (foods, logging, diet plans) were built as one milestone. The specs fix the numbers; they leave open where foods come from, how raw and cooked are kept apart, how logging works offline, and when a maintenance change is applied.

## Decision
1. **Three pure engines, every number in yaml.** `domain/macros.py` (targets, rails, day types), `domain/maintenance.py` (trend and adaptive TDEE) and `domain/nutrients.py` + `domain/diet.py` (gram totals, recipes, planner). Numbers live in `science_defaults.yaml → nutrition`, graded, `reviewed_by: null`. Targets store `source = calculated` and `formula_version` (rule 8). A database check keeps 4P + 4C + 9F within 2% or 5 kcal of the calories.
2. **Rails clamp and say so.** The calorie floor, 25% maximum deficit and 1.0%/week maximum rate are applied after the user's choice. The response names each rail that changed the result. The eating-disorder screen blocks a deficit, an underweight BMI blocks fat loss, and special situations withhold the targets with a "see a professional" notice. These rules come from the M1 screening.
3. **Weight is read as a trend.** EWMA with `trend_alpha` per day, recomputed for the whole series on each write (`trend_formula_version = ewma_daily:1`). The first weigh-in has no trend.
4. **Maintenance is a proposal, not a change.** `latest_maintenance` returns `insufficient_data` until the window has enough days, complete logged days and weigh-ins. It then blends the observed TDEE with the formula: 50% trust at 14 days, rising to 100% at 28. A change of 2% or less is noise; any change is capped at 10%. Targets change only when the user approves. Auto-adjust is **off** by default and lives in `user_preferences.maintenance_auto_adjust`. The weekly Celery job (`forge.weekly_maintenance`, Monday 04:30) only proposes changes, unless the user has turned auto-adjust on.
5. **Foods.**
   - USDA FoodData Central SR Legacy (public domain, CC0) is the base: 143 curated foods, picked in `seed/food_picks.yaml` by `scripts/import_usda.py`.
   - Open Food Facts barcode results go into their **own table**, `barcode_products`, with the ODbL attribution and `share_alike = true` (ADR 0007). They can then be shown, exported or removed apart from everything else.
   - The OFF request sends only the barcode, with a generic User-Agent. A lookup that fails says so (503), and a product without full nutrition answers 404. Results are cached.
   - IFCT is **not** imported: no licence yet.
6. **Raw and cooked are different foods.** Each food has a `state` of `raw`, `cooked` or `as_sold`. A cooked food may point to its raw counterpart, with a `yield_factor` and `yield_formula`. Nothing converts silently: search shows the state, and the shopping list converts cooked to raw by yield and marks the line `converted_from_cooked`.
7. **Household measures are drafts.** Katori, cup and the other measures are FORGE estimates with `is_draft = true`, shown with "awaiting dietitian review; grams are more accurate". Logs always store grams.
8. **Food logs use the workout outbox.** A food log is a `food` entry in the same offline queue (ADR 0003, 0012). The server is idempotent on `client_op_id` and id: 201 the first time, 200 for a duplicate. Each entry freezes a nutrient snapshot, so later food edits never rewrite history (rule 6). Only days marked complete feed maintenance.
9. **Diet planner.**
   - Hard filters are never relaxed: diet type, allergens, restrictions and dislikes.
   - Halal only leaves out pork; certification is not checked, and the app says so.
   - Soft preferences are budget, prep time and region: they lower a food's rank but never remove it.
   - Tolerances come from yaml: calories ±5%, protein ≥ 95%, fat and carbohydrate ±10%, no main dish more than 3 times a week.
   - When the filters leave too little food, the plan reports which days missed, instead of breaking a filter.
   - Seeded per user and week, so the same request gives the same plan.

## Not done
- IFCT and Indian regional coverage; only 143 foods (target 300).
- Photo food logging (moved to M8), the low-energy-availability flag, cycle-aware tolerance widening, and simplifying plans by adherence.
- Custom foods have no allergen picker; they save with no allergen tags.
- The barcode camera was not tested on a real device; the simulator test used manual entry.
- **Cold-start trend lag.** The EWMA trend starts at the first weigh-in and lags a steady loss by about (1 − α)/α days of change. The first window after a user starts weighing in therefore under-reads weight change, so it under-reads TDEE when losing and over-reads it when gaining. Seeded on the simulator: true ≈ 2650 kcal, read 2472. The 8-week simulation passes because start and end lags cancel. Possible fixes are to start the window only after about 1/α days of weigh-ins, or to fit a regression to raw weights. Either changes a science rule, so it waits for review.
- All defaults await dietitian review (science spec §10).

## Consequences
Targets, logs and plans can be reproduced from stored inputs and formula versions. ODbL rows can be removed in one table. Changing a default changes only future targets and proposals.
