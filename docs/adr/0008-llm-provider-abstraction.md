# 0008 — LLM provider abstraction

Status: accepted (M8, see ADR 0016) · Build plan §1 #12, §5.7 · Science spec §8

## Context
No LLM provider has been chosen. Whatever is chosen, the model must never be the source of a number about the user, and the rest of the app must keep working when the model is unavailable.

## Decision
- `coach/llm/client.py` defines an `LLMClient` protocol: `complete(messages, tools, limits) → LLMResponse`. One adapter per provider. Nothing outside `coach/` imports it.
- **Read tools** return deterministic data from services. **Write tools are proposals**: they create a `pending_actions` row that the user confirms in the UI. The model has no direct write path.
- Guardrails, all outside the model:
  - per-user rate and cost caps, maximum tool-call depth;
  - an output validator that checks every number in a reply against the tool results of that turn;
  - a refusal path for diagnosis, medication and the other items in science spec §2.4;
  - user-entered text (food names, notes, exercise names) is passed as data and never as instructions;
  - every exchange is recorded in `recommendation_audit_logs`.
- A feature flag and circuit breaker switch the coach off without affecting any other module.
- CI runs the adversarial suite against a **stubbed** client. Runs against a live model are periodic, not per commit.
- Safety rails are re-validated in `domain/` when a proposal is confirmed, so a model that argues its way past a prompt still cannot write an unsafe target.

## Open
Provider: Anthropic Claude (`coach/llm.py`), switched off by default with a $0 cap. Data-processing terms and hosting region (DPDP Act) must be settled before it is switched on; until then only the rules coach answers. The module is `coach/llm.py`, not `coach/llm/client.py`.

## Consequences
The validator will sometimes reject a correct reply that rounds differently; the fallback is a deterministic template answer built from the tool results.
