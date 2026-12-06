# 0007 — Data licensing

Status: proposed (M0) · Build plan §1 #8, #9 · Rules 11 and 15

## Context
Food and exercise data come from sources with different terms. Getting this wrong can force a database rebuild or a takedown after launch.

## Decision
- A `data_sources` row (name, licence, licence URL, attribution text, share-alike flag, reviewer, review date) must exist **before** any import. Every food, exercise, exercise-media and library-programme row has a non-null `data_source_id`.
- Import scripts refuse to run without a `data_source` whose `reviewed_at` is set.
- `docs/data-sources.md` is the human-readable register and the source for the in-app attribution screen.
- User-created foods and exercises use a built-in `user_generated` source and stay in the user's namespace.
- Reference PDFs, competitor apps and "inspired by" products are **design examples only**. No wording, branding, imagery or programme text is copied. Seed programmes and exercise descriptions are written from scratch.

## Sources under consideration (terms to be confirmed by legal review before any import)
| Source | Expected position | Risk to check |
|---|---|---|
| USDA FoodData Central | Public-domain style terms | Attribution wording |
| Open Food Facts | ODbL database licence | Attribution **and share-alike** on derived databases; keep its rows separable from other data |
| Indian Food Composition Tables (NIN) | Published tables | Whether redistribution inside an app is permitted at all |
| Exercise media | None chosen | Must be licensed or self-produced |

These positions are from general knowledge and are **not verified**. Nothing is imported in M0.

## Consequences
- Open Food Facts rows are kept identifiable so share-alike obligations can be met or the data removed.
- Regional Indian food coverage may depend on a licence that takes time to obtain; user-created foods with a review queue are the fallback.
