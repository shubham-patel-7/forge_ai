"""Accounts, tokens, consent, export and deletion."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app import storage
from app.common.schemas import Accepted
from app.db.models import AccountJob, UserPreferences
from app.db.models import Consent as ConsentRow
from app.db.models import User as UserRow
from app.deps import CurrentUser, RequestInfoDep, SessionDep, SettingsDep, current_user
from app.domain.science_config import ScienceDefaults
from app.modules.auth import service
from app.modules.auth.schemas import (
    Consent,
    ConsentInput,
    ExportJob,
    LoginRequest,
    Preferences,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    User,
    UserUpdate,
)
from app.ratelimit import RateLimiter, get_rate_limiter
from app.science import get_science_defaults

public = APIRouter(prefix="/auth", tags=["auth"])
router = APIRouter(tags=["auth"], dependencies=[Depends(current_user)])

LimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
ScienceDep = Annotated[ScienceDefaults, Depends(get_science_defaults)]


def _user(row: UserRow) -> User:
    return User(
        id=row.id,
        email=row.email,
        email_verified=row.email_verified,
        status=row.status,
        created_at=row.created_at,
    )


def _preferences(row: UserPreferences) -> Preferences:
    return Preferences(
        unit_system=row.unit_system,
        bmi_cutoff_set=row.bmi_cutoff_set,
        bmr_equation=row.bmr_equation,
        day_type_targets_enabled=row.day_type_targets_enabled,
        maintenance_auto_adjust=row.maintenance_auto_adjust,
        cycle_aware_mode=row.cycle_aware_mode,
    )


def _consent(row: ConsentRow) -> Consent:
    return Consent(
        purpose=row.purpose,
        document_version=row.document_version,
        granted=row.granted,
        recorded_at=row.recorded_at,
    )


def _export(job: AccountJob) -> ExportJob:
    url = None
    if job.status == "done" and job.result_object_key:
        url = storage.signed_download_url(job.result_object_key)
    return ExportJob(job_id=job.id, status=job.status, download_url=url)


@public.post("/register", response_model=TokenPair, status_code=201, summary="Create an account")
async def register(
    body: RegisterRequest,
    session: SessionDep,
    settings: SettingsDep,
    limiter: LimiterDep,
    cfg: ScienceDep,
    info: RequestInfoDep,
) -> TokenPair:
    return await service.register(session, settings, limiter, cfg, info, body)


@public.post("/login", response_model=TokenPair, summary="Exchange credentials for tokens")
async def login(
    body: LoginRequest,
    session: SessionDep,
    settings: SettingsDep,
    limiter: LimiterDep,
    info: RequestInfoDep,
) -> TokenPair:
    return await service.login(session, settings, limiter, info, body)


@public.post("/refresh", response_model=TokenPair, summary="Rotate the refresh token")
async def refresh(
    body: RefreshRequest,
    session: SessionDep,
    settings: SettingsDep,
    limiter: LimiterDep,
    info: RequestInfoDep,
) -> TokenPair:
    return await service.refresh(session, settings, limiter, info, body.refresh_token)


@router.post("/auth/logout", status_code=204, summary="Revoke the current token family")
async def logout(ctx: CurrentUser, session: SessionDep, info: RequestInfoDep) -> None:
    await service.logout(session, ctx, info)


@router.get("/users/me", response_model=User, summary="Current account")
async def get_me(ctx: CurrentUser, session: SessionDep) -> User:
    return _user(await service.get_user(session, ctx))


@router.patch("/users/me", response_model=User, summary="Change email or password")
async def update_me(
    body: UserUpdate, ctx: CurrentUser, session: SessionDep, info: RequestInfoDep
) -> User:
    return _user(await service.update_user(session, ctx, info, body))


@router.delete("/users/me", response_model=Accepted, status_code=202, summary="Delete the account")
async def delete_me(ctx: CurrentUser, session: SessionDep, info: RequestInfoDep) -> Accepted:
    job = await service.request_deletion(session, ctx, info)
    return Accepted(job_id=job.id, status="queued")


@router.get("/users/me/preferences", response_model=Preferences, summary="Display preferences")
async def get_preferences(ctx: CurrentUser, session: SessionDep) -> Preferences:
    return _preferences(await service.get_preferences(session, ctx))


@router.put("/users/me/preferences", response_model=Preferences, summary="Replace preferences")
async def put_preferences(body: Preferences, ctx: CurrentUser, session: SessionDep) -> Preferences:
    return _preferences(await service.put_preferences(session, ctx, body))


@router.get("/users/me/consents", response_model=list[Consent], summary="Current consent state")
async def list_consents(ctx: CurrentUser, session: SessionDep) -> list[Consent]:
    return [_consent(row) for row in await service.list_consents(session, ctx)]


@router.post(
    "/users/me/consents", response_model=Consent, status_code=201, summary="Record consent"
)
async def record_consent(
    body: ConsentInput,
    ctx: CurrentUser,
    session: SessionDep,
    settings: SettingsDep,
    info: RequestInfoDep,
) -> Consent:
    return _consent(await service.record_consent(session, settings, ctx, info, body))


@router.post(
    "/users/me/export", response_model=ExportJob, status_code=202, summary="Start an export"
)
async def start_export(ctx: CurrentUser, session: SessionDep, info: RequestInfoDep) -> ExportJob:
    return _export(await service.start_export(session, ctx, info))


@router.get("/users/me/export/{job_id}", response_model=ExportJob, summary="Export job status")
async def get_export(job_id: UUID, ctx: CurrentUser, session: SessionDep) -> ExportJob:
    return _export(await service.get_export(session, ctx, job_id))
