# 0005 — Activity multiplier and TDEE policy

Status: proposed (M0), built in M1 and M6 · Build plan §1 #5, #7 · Science spec §3

## Context
Adding logged workout calories on top of an activity-multiplier TDEE counts the same exercise twice and tells people to eat more than they burn. Self-reported activity is also usually overstated.

## Decision
- **BMR:** Mifflin-St Jeor by default. The sex constant is +5, −161, or the midpoint (−78) at the user's choice. Katch-McArdle is used only when body fat is `measured` or `user_entered`, never when it is `estimated` (for example from the Navy method).
- **TDEE = BMR × activity multiplier.** The multiplier is defined as already including planned training.
- **Logged workout calories are never added to the calorie target.** The preference `exercise_calories_added` exists, is `false`, and is shown with help text explaining why. Changing this policy needs a new ADR.
- When a user sits between two activity levels, the lower one is chosen.
- Wearable data, when added in M9, may refine the multiplier. It never adds calories.
- Every TDEE is labelled a **starting estimate** (`source = calculated`, formula name and version stored) until adaptive maintenance has enough data to replace it.
- BMI is displayed with its caveat and is never an input to a calorie or macro target. It is used only for the safety checks in science spec §2.1 (underweight) and the protein basis rule for BMI ≥ 30.

## Consequences
Users coming from apps that "earn back" exercise calories will expect that behaviour. The help text and the coach both explain the policy.
