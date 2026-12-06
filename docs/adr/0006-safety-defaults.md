# 0006 — Safety defaults

Status: proposed (M0) · Build plan §1 #6 · Science spec §2 (binding)

## Context
The app tells real people what to eat and lift. The product spec left safety scope undefined. Science spec §2 defines hard constraints that may not be weakened without asking the product owner.

## Decision
1. **18+ only** at launch. Enforced at registration in the service and by a database check.
2. **Screening at onboarding**, storing only an outcome flag, acknowledgement and questionnaire version, never the answers:
   - PAR-Q+-style: any "yes" → doctor-check copy, acknowledgement, low-intensity programmes only until clearance is confirmed.
   - SCOFF-style, positive at ≥ 2: no deficit, no weight-loss goal, no body-weight-focused features.
   - Special situations (pregnancy/postpartum, medicated diabetes, kidney disease, heart disease or uncontrolled hypertension, recent surgery/injury): no automatic calorie or protein targets. Kidney flag: never offer protein above 2.0 g/kg.
   - BMI < 18.5: no weight-loss goal.
3. **Numeric rails** live in `apps/api/app/domain/science_defaults.yaml` under `safety_rails`, each with value, unit, evidence grade, source and review fields. M0 ships exactly the science spec §2.2 defaults:

   | Rail | Default |
   |---|---|
   | Minimum daily calories | 1,500 kcal male / 1,200 kcal female; "other" uses the higher |
   | Maximum deficit | 25% below maintenance |
   | Maximum planned loss rate | 1.0% body weight per week |
   | Observed-loss flag | > 1.25% per week for 2 consecutive weeks |
   | Low energy availability flag | < 30 kcal per kg fat-free mass per day |
   | Maximum auto-suggested weekly volume | 25 hard sets per muscle group |
   | Maximum single load jump | 10% |

4. **Rails are enforced in `domain/`**, at one choke point per engine, and re-checked when a pending action is confirmed. When a rail changes a result the user is told (`clamped_by_rail`, `clamp_reason`).
5. **No API, admin screen or coach tool can change a rail.** Rails change only by editing the YAML in a reviewed pull request. A test asserts no rail is weaker than the science spec default.
6. "Something feels wrong" button and stop-and-seek-help copy in the active workout; pain flags block progression.
7. "Not medical advice" copy on calculators, targets and the coach. No diagnosis anywhere.

## Consequences
- Some users will be refused a goal they want. That is intended.
- **Launch blocker:** an exercise professional and a registered dietitian must review the science spec and this config (science spec §10). `reviewed_by` and `reviewed_at` are empty until then, and the app must not claim medical validation.
