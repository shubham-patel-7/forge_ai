# FORGE AI — UX blueprint

Status: approved at the end of M0; M1 screens are built.

> **Unverified against the product spec.** Spec §17 (tabs and submenus) was not available. The five tabs below are an assumption to confirm.

## 1. Design principles

1. **Built for the gym floor.** The screen is read at arm's length, mid-set, with one sweaty thumb. Numbers are large and tabular. Touch targets are at least 48 pt. The primary action sits in the lower third.
2. **Dark first, one accent.** Near-black surfaces, high-contrast text, a single ember-orange accent for the one thing to do next. Light mode follows the system.
3. **Honest numbers.** Anything calculated or estimated has its own colour and a visible label. An estimate is never styled like a measurement (rule 8, rule 16).
4. **Safety is never hidden.** Floors, caps and "not medical advice" copy are shown in place, not buried in settings. "Something feels wrong" is always one tap away in a workout.
5. **Never fake it.** No sample data, no placeholder charts. An empty area says what will be there and what the user can do now.
6. **Calm, not gamified.** Adherence is shown as a trend, never pass or fail. No streak-loss guilt, no body shaming.
7. **Accessible from the start.** Dynamic Type, VoiceOver labels, contrast at WCAG AA or better, no meaning carried by colour alone.

## 2. Design system (implemented in `apps/mobile/src/theme/`)

| Token group | Values |
|---|---|
| Colour (dark) | background `#0A0B0D`, surface `#14161A`, raised `#1C1F24`, border `#2A2E35`, text `#F5F6F7`, muted `#A3A9B2`, faint `#6B727C`, accent `#FF6B1A`, success `#3DDC97`, warning `#FFC857`, danger `#FF5A5F`, estimate `#8AB4FF` |
| Colour (light) | background `#F5F4F1`, surface `#FFFFFF`, text `#101214`, accent `#D9480F`, estimate `#1C5FD4` |
| Spacing | 4, 8, 12, 16, 24, 32, 48 |
| Radius | 8, 14, 20, pill |
| Type | display 34/800, title 24/700, heading 18/600, body 16/400, caption 13, label 12/700 uppercase, numeral 40/700 tabular |
| Touch target | 48 pt minimum |
| Haptics | selection on tab change; success on set completion (M3); warning on safety prompts |

Components: `Screen`, `AppText`, `Card`, `Pill`, `Button`, `Row`, `MilestoneState` (M0); `StepScreen`, `TextField`, `NumberField`, `ChoiceList`, `Chips`, `YesNo`, `Checkbox`, `Notice`, `MetricCard`, `NavRow` (M1). Screens never hard-code a colour or size.

## 3. Navigation map

```
Root stack
├─ (auth)                      M1   Welcome · Sign in · Register · Age gate
├─ (onboarding)                M1   Basics · Health check · Food and body image · Special situations · Training · Goal · Measurements · Summary
├─ (tabs)
│   ├─ Home                    M0 shell · M1 assessment · M3 today card · M8 daily plan
│   ├─ Train                   M2 library, programmes · M3 history
│   ├─ Nutrition               M6 targets, weight · M7 food log, plans
│   ├─ Progress                M5 strength, volume, PRs · M6 weight trend · M9 recovery
│   └─ Coach                   M8 chat, proposals
├─ workout/[id]   (full screen modal, no tab bar)        M3
├─ exercise/[id]  (detail)                               M2
├─ assessment     (all numbers with source labels, log today's weight)     M1
└─ settings       (profile, units and display, safety checks, privacy: consents, export, delete)   M1 · equipment M4
```

| Tab | Sub-screens |
|---|---|
| Home | Today card (training, play or rest day), targets for today's day type, readiness, pending proposals, sync status |
| Train | Active programme (weeks, phases, days), programme library, generate a plan, exercise library, custom exercises, workout history |
| Nutrition | Today's log, macro dashboard, weight log and trend, maintenance review, calculators, meal plan, shopping list |
| Progress | Strength per lift, volume per muscle, PRs, consistency, weight trend, recovery |
| Coach | Conversation, tool-result cards, confirm or decline proposals |

## 4. Screen list by milestone

| Milestone | Screens |
|---|---|
| M0 | Five-tab shell with honest empty states; Home shows live server status |
| M1 | Welcome, register (age gate, consents), sign in, onboarding steps (every spec §3 field, optional ones skippable), PAR-Q+-style screen, SCOFF-style screen, special situations, result and acknowledgement, assessment (BMI, BMR, TDEE, WHtR, body fat with source labels), profile edit, privacy (export, delete) |
| M2 | Exercise search and filters, exercise detail, custom exercise form, programme list, programme detail (weeks → days → slots), plan editor, generate-plan flow, programme library |
| M3 | Today card, active workout, set entry sheets per modality, rest timer, swap/skip/reorder, finish summary, history list and detail |
| M4 | Equipment manager, "equipment unavailable" sheet with alternatives. **As built:** each ticked item has "Yes / Light only / Often taken / Some days"; the workout card has "Equipment unavailable" (ask what is missing, then ranked swaps with a fidelity label, explanation and differences, or an honest "nothing is a fair swap" with the easier step) next to the library "Swap"; a one-time safety-pins note before heavy bench or squat; a warning on sign-out with unsent workout changes. |
| M5 | Recommendation chips, strength and volume charts, PR list, consistency. **As built:** on Train, an optional readiness check (sleep hours, sleep quality, tiredness, soreness; "Skip today") sits above Start; a poor answer reloads the day with fewer sets and a warning line. Each exercise card shows "Suggested: add load / repeat / …" with its reason, saved with today's plan so it works offline. The finish summary lists new records once synced (e1RM marked Estimate). Progress has consistency bars against the plan, an estimated-1RM line per lift, hard sets per muscle against the 25-set cap, and the record list. |
| M6 | Calorie and maintenance calculators, goal setup with rail notices, macro dashboard, weight log and trend, maintenance review |
| M7 | Food search, barcode scan, food detail and serving picker, day log, recipe and custom food builders, meal plan, shopping list. **As built (M6 + M7):** the Nutrition tab shows today's targets by day type ("Heavy day") with a Food log button; Meal plan, Goal and targets, Recipes and custom foods; a weight trend chart with today's weigh-in; the maintenance card (from your logs, from the formula, blended; Approve / Not now; auto-adjust off by default); steps and sleep. Add food has meal chips, search (raw, cooked and packaged labelled), Scan a barcode (camera or typed number), Create a food, Log a recipe, recent foods and saved meals. A food opens to meal, measure (household measures marked as drafts, or grams) and amount, with an energy preview and the source's attribution. The log groups by meal, offers "Save as meal" and asks "Is today fully logged?". Logging works offline through the workout outbox. |
| M8 | Coach chat, proposal cards, daily action plan. **As built:** the Coach tab lists "For you today" (insights with Important or Review badges, and any proposal with Confirm / Decline), proposals waiting from earlier chats, the conversation (each reply labelled Rules coach or AI coach, with the data it came from), "Try asking" chips and a text box. A confirmed proposal shows any rail that changed it. Home has a Coach card with the top four items, hidden when the coach is off or unreachable. With the coach off, the tab says so and nothing else changes. |
| M9 | Recovery check-in, health integrations, dashboard polish. **As built:** Home shows a "How did you sleep?" readiness card (Skip hides it for the session) until today's check-in exists. Progress has a "Recovery · last 14 days" card: 7-day average sleep, a note when short sleep keeps coming up, and one row per day (hours, tiredness, soreness, readiness). Faint, accent, success and warning text colours were adjusted to pass AA contrast in both themes. Health import is not built (needs a dev build). |

## 5. Active workout flow (M3)

> **As built in M3:** the readiness check, recommendation chip and PRs on the summary are not built (M5). One exercise is expanded at a time; its sets, "this hurt", swap, skip and reorder are inside the card. The header shows elapsed time, progress, a sync line in words ("Saved on this phone · waiting for signal") and "Something feels wrong". With no signal and an unfinished workout, the app opens straight into it.

```
Home "Today" card
   │ Start
   ▼
Readiness check (optional, 3 taps: sleep, soreness, fatigue)
   │   poor → suggest fewer sets and easier RIR; never cancel
   ▼
Workout screen ── header: elapsed time · progress % · sync dot · "Something feels wrong"
   │
   ├─ Exercise card (one expanded at a time)
   │    ├─ name · slot intent · previous performance
   │    ├─ recommendation chip with reason (M5)
   │    ├─ warm-up sets (visually separate, never counted)
   │    └─ working sets: one row per set
   │         [ ✓ ] reps · load · RIR        ← load × reps
   │         [ ✓ ] distance · time · effort ← sprint
   │         [ ✓ ] contacts · height        ← jump
   │         [ ✓ ] implement · distance     ← throw
   │         [ ✓ ] duration · zone / HR     ← zone 2
   │         [ ✓ ] duration · RPE           ← free activity
   │       actions: add set · skip set · note · flag pain
   │
   ├─ Completing a set → haptic → rest timer starts (notification when done)
   ├─ Exercise menu → Swap (alternatives with fidelity labels) · Skip · Reorder
   └─ Finish → summary (working sets, volume, PRs) → saved locally → syncs
```

Rules the UI enforces:

- An exercise shows "done" only when every set is completed or skipped. There is no exercise-level checkbox.
- Speed and power slots (sprints, jumps, throws, heavy 1–5 reps) show **no RIR field and no failure prompt**. They show "Quality dropped? Stop here."
- Heavy barbell squat, bench and deadlift ask for a spotter or safeties acknowledgement before allowing RIR 0.
- A pain flag blocks progression for that exercise, offers an alternative and keeps the history.
- Every change is saved on the phone first. The sync dot shows pending, syncing, synced or retrying. Killing the app or losing signal loses nothing.
- A swap keeps the planned exercise and records the performed one and the reason.

## 6. Copy rules

- Plain words, short sentences, one clear next step.
- "Estimated" and "based on what you logged" wherever a number is not measured.
- Never "burn off", "earn", "cheat", "bad food", "failed". Never comment on body shape.
- Medical questions get a brief, kind handover to a professional.

## 6a. What M1 established

- **Onboarding order.** Safety checks come before the goal, so an unsafe goal is never offered and then taken away.
- **Screening.** Neither answer is pre-selected or styled as "good". A result that limits features gets its own screen with the exact consequence and must be acknowledged. Answers are not kept on the phone or the server.
- **Numbers.** Estimates and calculations use the `estimate` colour and a visible "Estimate" or "Calculated" tag; a value the user typed is tagged "You entered". BMI wording is a range ("Above the healthy range"), never a judgement.
- **Units.** People type kg/cm or lb/ft; the app converts at the edge and the API only ever sees metric.
- **Sessions.** Tokens live in the Keychain, on this device only. An expired session renews silently; if the server is unreachable the app says so and shows nothing rather than stale data.
- **Not walked through on a device yet:** profile editing, the privacy screen's export and delete buttons, retaking a check, imperial entry, light mode for the new screens.

## 7. Open questions

1. Spec §17: are the five tabs and their sub-menus as listed here?
2. Brand: is ember orange on near-black acceptable, and is there a logo or wordmark?
3. Languages at launch: English only, or Hindi and others (affects layout and food names)?
