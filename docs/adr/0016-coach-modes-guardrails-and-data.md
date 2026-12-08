# 0016 — Coach: two modes, guardrails and data

Status: accepted (M8) · Build plan §5.7 · Science spec §2.4, §8 · SRS COA-1..6 · ADR 0008

## Context
The coach should cost nothing to run until the product owner chooses to pay for a model. It must never be the source of a number about the user, and the rest of the app must work without it (rule 2). The master PRD's example questions (§15) and insight rules (§16) are not in the repository, so the project drafted both from the science spec. They are listed in `docs/coach-examples.md`, marked as drafts.

## Decision
1. **Two modes behind one route.** `POST /coach/chat` always answers.
   - **Rules coach (default, $0).** `coach/rules_chat.py` matches the message to one of 13 intents by keyword, calls the same read tools as the AI, and fills a template: answer, data used, why, next step. A message with no match gets the list of questions it can answer.
   - **AI coach (built, off).** Claude through `coach/llm.py`, with adaptive thinking, `effort` low, strict tools and `tool_choice` auto. The system prompt and tools are cached. A refused or cut-off reply raises `LLMError`. It runs only when all of these hold: `coach_llm_enabled`, an API key, a monthly cap above 0, a priced model, the user's `ai_coach` consent, and no cap or breaker in the way. Otherwise the rules coach answers. Defaults: off, no key, **cap $0**.
2. **Shared tools, user bound on the server.** `coach/tools.py` has 10 read tools and 2 proposal tools, with strict Pydantic arguments (`extra=forbid`). No tool takes a user id, so a tool cannot reach another user's data. Tool results reach the model inside `<tool_data>` tags and are described to it as data, never instructions (COA-4).
3. **Proposals only (COA-2).** Proposal tools insert a `pending_actions` row and change nothing else. `POST /coach/actions/{id}/confirm` calls the owning service, the same one the app calls when the user makes the change by hand, so every rail runs again:
   - `calorie_target` → `set_goal` (floor, maximum deficit, rate cap, screening blocks; the clamp is reported);
   - `maintenance_adjust` → `targets.decide`;
   - `exercise_swap` → the live-workout swap (planned and performed exercise both kept, rule 6).

   Proposals expire after 48 h. A refused confirm is stored as `failed` with the reason; nothing changes. **Dropped from the plan:** `meal_plan`, because the planner takes allergens only from the request, so a coach proposal could leave them out (the coach points to the Meal plan screen instead); and `workout_change`, because no service applies a one-day change.
4. **Guardrails outside the model.**
   - **Safety screen first**, in both modes (`coach/safety.py`): urgent symptoms, distress, pain, diagnosis, medication, extreme diets, substances. The refusals quote no numbers.
   - **Number validator (COA-1)**: every number in an AI reply must match a tool result from that turn, after rounding, or the user's own message. Otherwise the rules answer replaces it, and the replacement is audited with the unsupported numbers.
   - **Limits (COA-6)**: a rate limit of 60 messages an hour; per user, 40 AI messages and $1 a day; a monthly cap across all users; at most 4 tool rounds; and a breaker that turns the AI path off for 5 minutes after 3 failures. The breaker is per process. Cost is computed from token usage and the price table in settings.
5. **Insights are rules, not AI.** `domain/insights.py` is pure, with tests. It has 8 draft rules (9 reason codes). Every threshold is in `science_defaults.yaml → coach`, grade C, `reviewed_by: null`. `GET /coach/recommendations` lists insights that need attention, then today's session, food left and habit targets, then tips. The Home "Today" card uses it. The AI never writes it.
6. **Data.**
   - `coach_conversations` and `coach_messages` (text, cards, mode, model, tokens, cost).
   - `pending_actions`.
   - `recommendation_audit_logs`, which hold hashes and versions, never message text.
   - Deleting a conversation is a **hard delete** (the ERD planned a soft delete; people expect a deleted chat to be gone). Deleting an account removes all of it, and export includes it.
   - **No app-level encryption** of message text: database encryption at rest is an infrastructure matter. ERD open question 5 is closed this way, and server-side search stays possible.
7. **CI never calls a model.** `FakeClient` scripts the model in tests. The red-team suite covers invented numbers, another user's data, a floor-breaking proposal, injection through a food name, a tool loop, caps, the breaker and missing consent (COA-5).

## Consequences
- The rules coach answers only the drafted questions; anything else gets the suggestion list.
- The validator will sometimes reject a correct AI reply that rounds differently. The user then gets the rules answer, which is still correct.
- Turning the AI on needs four settings and per-user consent. With the default cap of $0 it cannot spend money by accident.

## Not done
- Real model runs: no key and $0 by design. The periodic live red-team run starts when the AI is switched on.
- Photo food suggestions (`POST /coach/food-photo`) are built and tested against the fake model. They have no app button yet, because the AI is off.
- Expert review of the drafted questions, insight rules and refusal wording.
