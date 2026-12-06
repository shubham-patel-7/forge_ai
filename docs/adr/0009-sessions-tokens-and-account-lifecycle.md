# 0009 — Sessions, tokens and account lifecycle

Status: accepted (M1) · Build plan §1 #10, #12, §4 "Security / privacy"

## Context
The build plan fixes the outline: email and password with argon2id, a short-lived JWT access token, a rotating refresh token, rate limiting, an audit log, export and deletion from M1. This records the details that were left open.

## Decision
**Passwords.** argon2id with the library's current recommended parameters; hashes are upgraded on sign-in when the parameters change. Minimum length 10, no composition rules. A sign-in for an unknown address still runs one verification, so both cases cost the same and answer with the same message.

**Access token.** JWT, HS256, 15 minutes, audience `forge-api`. It carries the user id and the refresh-token family. The secret comes from `FORGE_JWT_SECRET`; staging and production refuse to start with the development value.

**Refresh token.** Opaque, random, 30 days, single use. Only its SHA-256 hash is stored. Each use rotates it within a *family*. Replaying an already-rotated token revokes the whole family, because the server cannot tell the thief from the owner. The mobile client therefore shares one refresh between concurrent requests.

**Immediate revocation.** Every request checks that the account is active and that the token's family still has a live refresh token. Sign-out, a password change (other devices) and account deletion therefore cut access at once rather than when the access token expires. Cost: one indexed query per request.

**Rate limiting.** Fixed window in Redis on register (per address), sign-in (per address and email) and refresh. If Redis cannot be reached the limiter continues from process memory and logs an error: limits become per-process, they never switch off.

**Audit log.** Append-only rows for registration, sign-in success and failure, refresh-token reuse, sign-out, account changes, consent changes, screening taken, export and deletion. Metadata is restricted to an allow-list of technical keys. It never holds health data: for a safety screen it records that one was taken, never the outcome.

**Consent.** Append-only; the newest row per purpose is current. `terms` and `health_data` are required and must name the current document version. They cannot be withdrawn in place: the way to withdraw them is to delete the account.

**Export.** A background job writes one JSON file to S3-compatible storage and the API returns a link signed for 15 minutes. Tables are discovered (every table with a `user_id` column), so tables added later are exported without anyone remembering. Password and token hashes are never exported.

**Deletion.** `DELETE /users/me` locks the account at once (status `pending_deletion`, all sessions revoked, the email freed for re-registration). A daily job permanently deletes accounts 30 days later (`account_deletion_grace_days`), together with their export files. Audit rows remain with the user reference removed.

## Consequences
- A lost refresh response on a bad connection can end a session (the retry looks like reuse). Accepted for the security gain; the user signs in again.
- There is no self-service undo during the 30-day grace period yet, and no email verification or password reset: both need an email provider, which is still an open question.
- The legal documents do not exist. Consents record document version `draft-1`. Real terms and a privacy policy are a launch blocker.
