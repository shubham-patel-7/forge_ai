# Data sources register

Human-readable companion to the `data_sources` table (ADR 0007). A source is added here, with its licence and attribution, **before** anything is imported from it.

**Imported:** only FORGE's own draft exercise catalogue (`apps/api/app/seed/`, M2). No third-party food, exercise or media data.

| Source | Use | Licence | Attribution text | Legal review | Status |
|---|---|---|---|---|---|
| FORGE original content | Exercise descriptions, cues, programmes; from M4 the curated swap pairs (from the science spec §5 table) and the alternatives gold set | Owned | none needed | n/a | Written from M2 |
| User generated | Custom foods, exercises, recipes | User's own; stays in the user's namespace | none | Terms of service wording needed | From M2 |
| USDA FoodData Central | Generic foods | To confirm | To confirm | Not done | Candidate (M7) |
| Open Food Facts | Packaged foods, barcodes | To confirm (ODbL expected: attribution and share-alike) | To confirm | Not done | Candidate (M7) |
| Indian Food Composition Tables | Regional foods | To confirm (redistribution rights unknown) | To confirm | Not done | Candidate (M7) |
| Exercise media | Demo images and video | None chosen | n/a | Not done | Must be licensed or self-produced |

Reference PDFs, competitor apps and the programme in science spec §11 are design examples only. No wording, branding or imagery from them is used (rule 15).
