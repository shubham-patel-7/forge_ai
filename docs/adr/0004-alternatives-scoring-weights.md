# 0004 — Alternatives engine weights

Status: accepted (M4); details settled in ADR 0013 · Build plan §1 #3, §5.3 · Science spec §5

## Context
The product spec gives equipment availability a 15% scoring weight **and** makes it a hard filter. After the filter, every remaining candidate scores the same on availability, so the weight does nothing.

## Decision
Keep equipment availability as a hard filter. Re-purpose the 15% as **resistance adequacy**: can the equipment the user has load this movement sensibly for this user's level? A bodyweight squat is "available" to a strong lifter but is not an adequate replacement for a leg press.

| Component | Weight | Method |
|---|---|---|
| Primary muscle similarity | 0.25 | Cosine similarity of muscle activation vectors |
| Movement pattern similarity | 0.25 | Pattern distance matrix, plus laterality, plane, loading profile |
| Training objective | 0.20 | Overlap of objective tags |
| Resistance adequacy | 0.15 | Load range of available equipment against the user's working loads |
| Difficulty / experience | 0.10 | Distance from user level |
| Preference | 0.05 | Favourites, history, dislikes |

Hard filters run first and keep the reason for each exclusion: equipment unavailable, contraindication matches a user limitation, difficulty more than one step above the user.

Fidelity labels: `close`, `partial`, `loose`. Thresholds and weights live in `science_defaults.yaml` (grade C) and are **tuned against the gold set** in `tests/golden/`, not by feel. Reviewed pairs in `exercise_equivalencies` outrank computed scores. Two different exercises never score as identical. Below the minimum score the engine returns `no_comparable_option` with the nearest regression or progression.

Explanations are built from templates over the score components. The LLM may paraphrase them and may not change them.

## Consequences
Resistance adequacy needs each equipment item's load range and the user's recent working loads, which adds fields to `equipment.load_profile` and `user_equipment.inventory`.
