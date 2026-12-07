# Data sources register

Human-readable companion to the `data_sources` table (ADR 0007). A source is added here, with its licence and attribution, **before** anything is imported from it.

**Imported:** FORGE's own draft exercise catalogue (`apps/api/app/seed/`, M2) and, from M7, 143 generic foods from USDA FoodData Central SR Legacy (`seed/food_picks.yaml`, `scripts/import_usda.py`). Open Food Facts products are fetched one barcode at a time and cached in their own table (ADR 0015). No exercise media.

| Source | Use | Licence | Attribution text | Legal review | Status |
|---|---|---|---|---|---|
| FORGE original content | Exercise descriptions, cues, programmes; draft household measures (katori, cup) from M7; from M4 the curated swap pairs (from the science spec §5 table) and the alternatives gold set | Owned | none needed | n/a | Written from M2 |
| User generated | Custom foods, exercises, recipes | User's own; stays in the user's namespace | none | Terms of service wording needed | From M2 |
| USDA FoodData Central: SR Legacy (April 2018) | Generic foods | Public domain (CC0 1.0), per fdc.nal.usda.gov | U.S. Department of Agriculture, Agricultural Research Service. FoodData Central: SR Legacy, 2018. fdc.nal.usda.gov | Not done (terms read, not legally reviewed) | Imported (M7), 143 foods |
| Open Food Facts | Packaged foods, barcodes | Open Database License (ODbL) 1.0: attribution and share-alike | Product data from Open Food Facts (openfoodfacts.org), available under the Open Database License. | Not done | Live lookup per barcode, cached in `barcode_products` (M7) |
| Indian Food Composition Tables | Regional foods | To confirm (redistribution rights unknown) | To confirm | Not done | Not imported: waiting for the publisher's permission |
| Exercise media | Demo images and video | None chosen | n/a | Not done | Must be licensed or self-produced |

Reference PDFs, competitor apps and the programme in science spec §11 are design examples only. No wording, branding or imagery from them is used (rule 15).
