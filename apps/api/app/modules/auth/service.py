"""Accounts, tokens, consent, export and deletion (ADR 0009)."""

import asyncio
import logging
from datetime import timedelta
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit, security
from app.common.ids import uuid7
from app.common.time import local_today, utcnow
from app.config import Settings
from app.db.models import AccountJob, Consent, RefreshToken, User, UserPreferences, UserProfile
from app.deps import AuthContext, RequestInfo, get_owned_or_404
from app.domain import screening
from app.domain.science_config import ScienceDefaults
from app.errors import ApiError
from app.modules.auth import repo
from app.modules.auth.schemas import (
    ConsentInput,
    LoginRequest,
    Preferences,
    RegisterRequest,
    TokenPair,
    UserUpdate,
)
from app.ratelimit import RateLimiter

log = logging.getLogger(__name__)

REQUIRED_CONSENTS = ("terms", "health_data")
INVALID_CREDENTIALS = ApiError(401, "invalid_credentials", "Email or password is incorrect.")
AGE_MESSAGE = (
    "FORGE is for adults aged 18 and over. We can't create an account for you yet, "
    "and nothing you entered has been saved."
)


def normalise_email(raw: str) -> str:
    try:
        return validate_email(raw, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise ApiError(422, "invalid_email", "Enter a valid email address.") from None


def _check_consent_version(consent: ConsentInput, settings: Settings) -> None:
    current = settings.legal_document_versions[consent.purpose]
    if consent.document_version != current:
        raise ApiError(
            422,
            "consent_version_mismatch",
            "That document version is not the current one.",
            {"purpose": consent.purpose, "current_version": current},
        )


async def _issue_tokens(
    session: AsyncSession,
    settings: Settings,
    user_id: UUID,
    *,
    family_id: UUID | None = None,
    device_label: str | None = None,
) -> tuple[TokenPair, RefreshToken]:
    raw, token_hash = security.new_refresh_token()
    row = RefreshToken(
        id=uuid7(),
        user_id=user_id,
        family_id=family_id or uuid7(),
        token_hash=token_hash,
        expires_at=utcnow() + timedelta(days=settings.refresh_token_ttl_days),
        device_label=device_label,
    )
    session.add(row)
    access, ttl = security.create_access_token(user_id, row.family_id, settings)
    return TokenPair(access_token=access, refresh_token=raw, expires_in=ttl), row


async def register(
    session: AsyncSession,
    settings: Settings,
    limiter: RateLimiter,
    cfg: ScienceDefaults,
    info: RequestInfo,
    body: RegisterRequest,
) -> TokenPair:
    await limiter.check(
        "register",
        info.client_ip,
        settings.rate_limit_register_max,
        settings.rate_limit_register_window_s,
    )
    email = normalise_email(body.email)

    # Age gate first (science spec §2.1): an under-18 sign-up stores nothing at all.
    if not screening.is_adult(body.date_of_birth, local_today(body.timezone), cfg):
        raise ApiError(403, "age_restricted", AGE_MESSAGE)

    granted = {c.purpose for c in body.consents if c.granted}
    missing = [p for p in REQUIRED_CONSENTS if p not in granted]
    if missing:
        raise ApiError(
            422,
            "consent_required",
            "You need to accept the terms and the use of your health data to create an account.",
            {"missing": missing},
        )
    if len({c.purpose for c in body.consents}) != len(body.consents):
        raise ApiError(422, "duplicate_consent", "Each consent may be given once.")
    for consent in body.consents:
        _check_consent_version(consent, settings)

    if await repo.live_user_by_email(session, email) is not None:
        raise ApiError(409, "email_taken", "An account with this email already exists.")

    user = User(
        id=uuid7(),
        email=email,
        password_hash=await asyncio.to_thread(security.hash_password, body.password),
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:  # lost a race with a concurrent sign-up for the same address
        await session.rollback()
        raise ApiError(409, "email_taken", "An account with this email already exists.") from None
    session.add(
        UserProfile(user_id=user.id, date_of_birth=body.date_of_birth, timezone=body.timezone)
    )
    session.add(UserPreferences(user_id=user.id))
    for consent in body.consents:
        session.add(
            Consent(
                user_id=user.id,
                purpose=consent.purpose,
                document_version=consent.document_version,
                granted=consent.granted,
            )
        )
    tokens, _ = await _issue_tokens(session, settings, user.id)
    audit.record(session, action="account.registered", user_id=user.id, info=info)
    await session.commit()
    return tokens


async def login(
    session: AsyncSession,
    settings: Settings,
    limiter: RateLimiter,
    info: RequestInfo,
    body: LoginRequest,
) -> TokenPair:
    email = body.email.strip().lower()
    await limiter.check(
        "login",
        f"{info.client_ip}:{email}",
        settings.rate_limit_login_max,
        settings.rate_limit_login_window_s,
    )
    user = await repo.live_user_by_email(session, email)
    # Always verify, even for an unknown address, so both cases take the same time.
    if not await asyncio.to_thread(
        security.verify_password, body.password, user.password_hash if user else None
    ):
        audit.record(
            session,
            action="login.failed",
            user_id=user.id if user else None,
            info=info,
        )
        await session.commit()
        raise INVALID_CREDENTIALS
    assert user is not None
    if user.status == "locked":
        raise ApiError(403, "account_locked", "This account is locked. Please contact support.")
    if user.status != "active":
        raise INVALID_CREDENTIALS

    if security.password_needs_rehash(user.password_hash):
        user.password_hash = await asyncio.to_thread(security.hash_password, body.password)
    tokens, _ = await _issue_tokens(session, settings, user.id, device_label=body.device_label)
    meta = {"device_label": body.device_label} if body.device_label else None
    audit.record(session, action="login.succeeded", user_id=user.id, info=info, meta=meta)
    await session.commit()
    return tokens


async def refresh(
    session: AsyncSession,
    settings: Settings,
    limiter: RateLimiter,
    info: RequestInfo,
    raw_token: str,
) -> TokenPair:
    await limiter.check(
        "refresh",
        info.client_ip,
        settings.rate_limit_refresh_max,
        settings.rate_limit_refresh_window_s,
    )
    invalid = ApiError(401, "invalid_refresh_token", "Please sign in again.")
    row = await repo.refresh_token_for_update(session, security.hash_refresh_token(raw_token))
    if row is None:
        raise invalid

    now = utcnow()
    if row.replaced_by_id is not None:
        # A token that was already rotated is being replayed: someone else may hold a copy.
        # Revoke the whole family so neither party keeps a session.
        await repo.revoke_family(session, row.family_id, now)
        audit.record(
            session,
            action="refresh.reuse_detected",
            user_id=row.user_id,
            info=info,
            meta={"reason": "rotated_token_replayed"},
        )
        await session.commit()
        raise ApiError(
            401, "refresh_token_reused", "This session was ended for safety. Please sign in again."
        )
    if row.revoked_at is not None or row.expires_at <= now:
        raise invalid
    user = await repo.live_user(session, row.user_id)
    if user is None or user.status != "active":
        raise invalid

    tokens, replacement = await _issue_tokens(
        session, settings, row.user_id, family_id=row.family_id, device_label=row.device_label
    )
    await session.flush()
    row.revoked_at = now
    row.replaced_by_id = replacement.id
    await session.commit()
    return tokens


async def logout(session: AsyncSession, ctx: AuthContext, info: RequestInfo) -> None:
    await repo.revoke_family(session, ctx.family_id, utcnow())
    audit.record(session, action="logout", user_id=ctx.user_id, info=info)
    await session.commit()


async def get_user(session: AsyncSession, ctx: AuthContext) -> User:
    return await get_owned_user(session, ctx)


async def get_owned_user(session: AsyncSession, ctx: AuthContext) -> User:
    user = await repo.live_user(session, ctx.user_id)
    if user is None:
        raise ApiError(401, "invalid_token", "This session has ended. Please sign in again.")
    return user


async def update_user(
    session: AsyncSession, ctx: AuthContext, info: RequestInfo, body: UserUpdate
) -> User:
    user = await get_owned_user(session, ctx)
    if body.email is None and body.new_password is None:
        return user
    if body.current_password is None or not await asyncio.to_thread(
        security.verify_password, body.current_password, user.password_hash
    ):
        raise ApiError(403, "password_required", "Enter your current password to make this change.")

    changed: list[str] = []
    if body.email is not None:
        email = normalise_email(body.email)
        if email != user.email.lower():
            if await repo.live_user_by_email(session, email) is not None:
                raise ApiError(409, "email_taken", "An account with this email already exists.")
            user.email = email
            user.email_verified = False
            changed.append("email")
    if body.new_password is not None:
        user.password_hash = await asyncio.to_thread(security.hash_password, body.new_password)
        # Every other device is signed out; this one stays.
        await repo.revoke_all(session, user.id, utcnow(), keep_family=ctx.family_id)
        changed.append("password")
    if changed:
        audit.record(
            session,
            action="account.updated",
            user_id=user.id,
            info=info,
            meta={"fields": changed},
        )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ApiError(409, "email_taken", "An account with this email already exists.") from None
    return user


async def request_deletion(
    session: AsyncSession, ctx: AuthContext, info: RequestInfo
) -> AccountJob:
    """Lock the account out now; the purge job removes the data after the grace period."""
    user = await get_owned_user(session, ctx)
    now = utcnow()
    user.status = "pending_deletion"
    user.deleted_at = now
    await repo.revoke_all(session, user.id, now)
    job = AccountJob(id=uuid7(), user_id=user.id, kind="delete", status="queued")
    session.add(job)
    audit.record(
        session,
        action="account.deletion_requested",
        user_id=user.id,
        info=info,
        resource_type="account_job",
        resource_id=job.id,
    )
    await session.commit()
    return job


async def get_preferences(session: AsyncSession, ctx: AuthContext) -> UserPreferences:
    return await repo.preferences(session, ctx.user_id)


async def put_preferences(
    session: AsyncSession, ctx: AuthContext, body: Preferences
) -> UserPreferences:
    prefs = await repo.preferences(session, ctx.user_id)
    for field, value in body.model_dump().items():
        setattr(prefs, field, value)
    await session.commit()
    return prefs


async def list_consents(session: AsyncSession, ctx: AuthContext) -> list[Consent]:
    return await repo.current_consents(session, ctx.user_id)


async def record_consent(
    session: AsyncSession,
    settings: Settings,
    ctx: AuthContext,
    info: RequestInfo,
    body: ConsentInput,
) -> Consent:
    _check_consent_version(body, settings)
    if body.purpose in REQUIRED_CONSENTS and not body.granted:
        raise ApiError(
            409,
            "consent_is_required",
            "FORGE cannot work without this consent. To withdraw it, delete your account "
            "in Settings, Privacy.",
        )
    consent = Consent(
        id=uuid7(),
        user_id=ctx.user_id,
        purpose=body.purpose,
        document_version=body.document_version,
        granted=body.granted,
    )
    session.add(consent)
    audit.record(
        session,
        action="consent.recorded",
        user_id=ctx.user_id,
        info=info,
        meta={"purpose": body.purpose, "granted": body.granted},
    )
    await session.commit()
    await session.refresh(consent)
    return consent


async def start_export(session: AsyncSession, ctx: AuthContext, info: RequestInfo) -> AccountJob:
    """Queue an export. A second request while one is open returns the open job."""
    from app.workers.tasks import export_user_data  # local import: workers import this package

    existing = await repo.open_job(session, ctx.user_id, "export")
    if existing is not None:
        return existing
    job = AccountJob(id=uuid7(), user_id=ctx.user_id, kind="export", status="queued")
    session.add(job)
    audit.record(
        session,
        action="export.requested",
        user_id=ctx.user_id,
        info=info,
        resource_type="account_job",
        resource_id=job.id,
    )
    await session.commit()
    try:
        export_user_data.delay(str(job.id))
    except Exception:  # the broker is down: do not leave a job that will never run
        log.exception("could not queue export job")
        job.status = "failed"
        job.completed_at = utcnow()
        await session.commit()
        raise ApiError(
            503, "export_unavailable", "Exports are unavailable right now. Please try again later."
        ) from None
    await session.refresh(job)
    return job


async def get_export(session: AsyncSession, ctx: AuthContext, job_id: UUID) -> AccountJob:
    job = await get_owned_or_404(session, AccountJob, job_id, ctx.user_id)
    if job.kind != "export":
        raise ApiError(404, "not_found", "Resource not found.")
    return job
