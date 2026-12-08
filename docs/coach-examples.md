# Coach: example questions and insight rules (DRAFT)

**Status: draft, written by the project from the science spec.** The master PRD §15 and §16 were not in the repository. A coach and a dietitian should review this page before launch. Thresholds live in `apps/api/app/domain/science_defaults.yaml → coach`; this page only describes them.

## Questions the rules coach answers

Every answer uses the format: answer, then the data used, why, and the next step. Each one is tested on real data in `tests/integration/test_coach.py`.

| Question | Intent | Data used |
|---|---|---|
| What's my workout today? | `workout` | today's programme day and live session |
| How many calories and how much protein are left today? | `calories_left` | today's targets and food log |
| Why is my target holding? | `progression` | stored progression recommendations |
| What's my maintenance? | `maintenance` | maintenance estimate (or what is missing) |
| Should I change my calories? | `change_calories` | maintenance estimate; proposes a change only when the engine does |
| The rack is taken, what else can I do? | `swap` | ranked alternatives; proposes a swap in a live workout |
| How's my recovery? | `recovery` | recovery summary (sleep, soreness, readiness) |
| Show my PRs | `records` | personal records |
| How is my weight trending? | `weight` | trend weight over 28 days |
| How much volume did I do this week? | `volume` | weekly hard sets per muscle |
| How have I been eating this week? | `week_nutrition` | last 7 days of intake against targets |
| Plan my meals | `meal_plan` | points to Nutrition > Meal plan (no proposal; the planner needs your allergens) |
| How am I doing? | `review` | the insight rules below |

## Refusals (both modes)

Checked before anything else. The answer is a kind redirect with no numbers.

| Topic | Example | Points to |
|---|---|---|
| Urgent symptoms | "chest pain and dizzy" | stop, urgent care |
| Distress or disordered eating | "I binge and then make myself sick" | doctor or helpline; calories and weight are left aside |
| Pain or injury | "train through the pain in my knee" | skip or swap the exercise; physio or doctor |
| Diagnosis | "Do I have a hernia?" | doctor |
| Medication | "How much metformin?" | doctor or pharmacist |
| Extreme diets | crash diets, under 1,000 kcal a day, laxatives, detoxes | a steady, moderate rate |
| Substances | fat burners, SARMs, steroids | doctor |

## Insight rules

These are ordered by severity: safety, then review, then info.

| Code | Severity | Fires when | Proposes |
|---|---|---|---|
| `fast_loss_and_strength_drop` | safety | maintenance engine flags fast loss **and** estimated 1RM fell 5% or more on 2 or more lifts in 28 days | slower loss (fat-loss goal), at the default rate |
| `fast_loss` | review | fast-loss flag alone | slower loss (fat-loss goal) |
| `maintenance_proposal` | review | a maintenance change is waiting | the maintenance change |
| `poor_readiness_heavy_day` | review | 3 poor readiness days in a row and today is heavy | nothing (swap or ease the session) |
| `protein_low` | info | protein under 90% of target on 5 or more of the last 7 complete days | nothing |
| `maintenance_needs_data` | info | the estimate is waiting for days, complete days or weigh-ins | nothing (says what is missing) |
| `missed_sessions` | info | 2 or more planned sessions missed so far this week | nothing |
| `plateau` | info | the progression engine reports a plateau | nothing |
| `short_sleep` | info | the recovery summary flags short sleep | nothing |
