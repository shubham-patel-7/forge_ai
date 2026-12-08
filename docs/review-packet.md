# Review packet for the coach, dietitian and legal reviewers (science spec §10)

Nothing in FORGE has been reviewed by a qualified person yet. Every value below is a draft
written from the science spec and its cited sources. Reviewers sign off by filling in
`reviewed_by` and `reviewed_at` on each entry (or sending a marked-up copy); any change goes in
as a normal code change with its golden test updated.

## How to read the values

All numbers live in `apps/api/app/domain/science_defaults.yaml`. Each has a value, an evidence
grade and a source:

- **A** meta-analysis or position stand: 26 values
- **B** controlled trials: 30 values (some marked B/C)
- **C** practitioner consensus (a reasonable default, not proven): 166 values

**222 of 222 values have `reviewed_by: null`.** The C-grade values are where review matters most.

## Who reviews what

| Section of the YAML | Values | Reviewer | Notes |
|---|---:|---|---|
| `safety_rails` | 14 | coach **and** dietitian | calorie floors, deficit and loss-rate caps, age gates. A test fails if any is weaker than spec §2; loosening one needs the product owner. |
| `assessment` | 26 | dietitian | BMR/TDEE equations, activity multipliers, BMI bands (including Asian cut-offs), body-fat methods |
| `training` | 36 | coach; sprint and plyometric parts by an S&C coach | volume, rest, RIR, set and rep ranges, warm-ups, sprint contacts, readiness gate, recovery spacing |
| `alternatives` | 30 | coach | scoring weights for exercise swaps |
| `pattern_similarity` | 17 | coach | how alike movement patterns are |
| `profile_similarity` | 10 | coach | how alike muscle profiles are |
| `progression` | 31 | coach | load steps, double progression, e1RM limits, deload triggers, readiness trims |
| `nutrition` | 50 | dietitian | protein per kg, fat floor, carb periodisation, maintenance window, adjustment steps, trend smoothing |
| `coach` | 8 | coach and dietitian | insight thresholds (short sleep, fast loss, protein gaps) |

## Other drafts to review

| What | Where | Reviewer |
|---|---|---|
| Alternatives gold set (which swaps must and must not be suggested) | `apps/api/tests/golden/alternatives_gold.yaml` | coach |
| Programme day templates (original, marked DRAFT) | `apps/api/app/seed/programmes.yaml` | coach |
| Rules-coach questions and the 9 insight rules, with example replies | `docs/coach-examples.md` | coach and dietitian |
| Coach refusal wording (diagnosis, medication, extreme diets, distress) | `apps/api/app/coach/` | legal and clinical |
| Screening questions (PAR-Q style, 7; eating screen SCOFF style, 5) and what each answer does | `apps/mobile/src/onboarding/questions.ts`, `apps/api/app/domain/screening.py` | legal and clinical |
| Screening result messages and referral copy | `apps/api/app/modules/profiles/service.py` (`screening_message`, `goal_block_message`) | legal and clinical |
| Diet-plan output on real targets, Indian portions, raw and cooked yields | generate plans in the app; food data in `apps/api/app/seed/` | dietitian |
| Citations: re-check each `source` against the original | the YAML | coach and dietitian |
| Terms, privacy policy, consent text (version `draft-1`), disclaimers | not written yet | legal |

## Questions we most want answered

1. Are the calorie floors and the maximum weekly loss rate right for an Indian adult population?
2. Is the eating-screen response (a deficit is blocked, the person is pointed to help)
   appropriate, and is its wording safe?
3. Should poor readiness trim sets by the current amount, or less?
4. Are the protein targets right for vegetarians eating mostly plant protein?
5. Is 3 nights under 6 h in 7 the right trigger for the "Short sleep keeps coming up" note, and is the wording right?
