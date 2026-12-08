# Store privacy answers (DRAFT, for legal review)

Drafted in M9 from what the API actually stores (the export covers every table, so the export
document is the source of truth). Re-check before every submission: **any new SDK
(crash reporting, analytics, HealthKit) changes these answers.**

Today the app has no analytics, advertising or crash-reporting SDK, and no HealthKit or
Health Connect access.

## What is collected

| Data | Examples | Why | Linked to the person | Optional |
|---|---|---|---|---|
| Contact info | email | account, sign-in | yes | no |
| Health and fitness | weight, body measurements, screening answers (PAR-Q style, eating screen), sleep, soreness, fatigue, pain flags, workouts, sets, records | the product: plans, targets, progression, safety rules | yes | weight and profile needed for targets |
| Other personal info | date of birth, sex for equations, height, timezone, region, diet type | age gate, calorie equations, local-date logs | yes | no |
| Food and nutrition logs | foods, portions, meals, recipes, habits (steps, sleep typed by the person) | food log and targets | yes | yes |
| User content | coach messages | answering questions | yes | yes; AI coach needs separate consent |
| Photos | food photo for AI suggestions | sent to the model provider once, **never stored** | not stored | yes; AI coach only, off at launch |
| Identifiers | account id, refresh-token family per device | sign-in | yes | no |

**Not collected:** location, contacts, browsing history, purchases, advertising identifiers,
audio, precise device data.

**Camera:** used only to read a barcode; the image never leaves the phone, only the number does.

## Third parties

| Who | What they receive | When |
|---|---|---|
| Open Food Facts | the barcode number only, not who scanned it | barcode not yet in our cache |
| Model provider (Anthropic) | a data digest and the message, or the food photo | only if the AI coach is switched on **and** the person gave `ai_coach` consent |
| Hosting provider | everything, as processor | always (region to be decided) |

Nothing is sold or shared for advertising. No data is used to track people across apps.

## Apple App Store "App Privacy" answers

- **Data used to track you:** none.
- **Data linked to you:** Health & Fitness, Contact Info (email), Identifiers (user id),
  User Content (coach messages), Other Data (date of birth, sex, height).
- **Data not linked to you:** none.
- **Purposes for all of the above:** App Functionality. Not: Analytics, Advertising,
  Product Personalisation by third parties.

## Google Play "Data safety" answers

- **Collected:** Personal info (email, date of birth); Health and fitness (health info,
  fitness info); Messages (in-app coach messages); App activity (in-app actions); Photos (food
  photo, processed ephemerally, only if AI coach on).
- **Shared:** none for Google's definition, except the model provider acting for us when the
  AI coach is on (service provider, which Play does not count as sharing; legal to confirm).
- **Encrypted in transit:** yes, once hosted: the API does not enforce HTTPS itself, so the load
  balancer must terminate TLS and refuse plain HTTP. Confirm at deployment.
- **Deletion:** in-app "Delete account" signs out every device at once and purges after the
  grace period; a web deletion link is also required by Play (**not built**).
- **Independent security review:** no (pen test pending).

## Consents recorded (per purpose, versioned)

`terms` and `health_data` (required), `ai_coach` (optional), `analytics` and `marketing`
(optional, nothing uses them yet). Withdrawal is recorded the same way.

## Open items for legal

1. A web page for account deletion (Google Play requirement).
2. Privacy policy and terms text; the consent document version is still `draft-1`.
3. DPDP Act: consent notice wording, grievance officer, data-fiduciary details, hosting region.
4. Age gate: confirm the minimum age and parental-consent rules per market.
