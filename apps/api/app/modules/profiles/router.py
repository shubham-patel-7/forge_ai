"""Profile, safety screening, measurements and assessment."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.common.schemas import Cursor, Limit, Page
from app.deps import CurrentUser, RequestInfoDep, SessionDep, current_user
from app.domain.science_config import ScienceDefaults
from app.modules.profiles import service
from app.modules.profiles.schemas import (
    Assessment,
    ClearanceConfirmation,
    Limitations,
    Measurement,
    Profile,
    ScreeningResult,
    ScreeningSubmission,
)
from app.science import get_science_defaults

router = APIRouter(prefix="/profile", tags=["profiles"], dependencies=[Depends(current_user)])
ScienceDep = Annotated[ScienceDefaults, Depends(get_science_defaults)]


@router.get("", response_model=Profile, summary="Onboarding profile")
async def get_profile(ctx: CurrentUser, session: SessionDep) -> Profile:
    return await service.get_profile(session, ctx)


@router.put("", response_model=Profile, summary="Create or replace the profile")
async def put_profile(
    body: Profile, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> Profile:
    return await service.put_profile(session, ctx, cfg, body)


@router.post(
    "/screening",
    response_model=list[ScreeningResult],
    status_code=201,
    summary="Safety screen. Answers are evaluated and discarded; only outcomes are stored",
)
async def submit_screening(
    body: ScreeningSubmission,
    ctx: CurrentUser,
    session: SessionDep,
    cfg: ScienceDep,
    info: RequestInfoDep,
) -> list[ScreeningResult]:
    return await service.submit_screening(session, ctx, cfg, info, body)


@router.post(
    "/screening/clearance",
    response_model=ScreeningResult,
    status_code=201,
    summary="Confirm that a doctor has cleared the user to train",
)
async def confirm_clearance(
    body: ClearanceConfirmation,
    ctx: CurrentUser,
    session: SessionDep,
    cfg: ScienceDep,
    info: RequestInfoDep,
) -> ScreeningResult:
    return await service.confirm_clearance(session, ctx, cfg, info)


@router.get("/screening", response_model=list[ScreeningResult], summary="Current screening flags")
async def get_screening(
    ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> list[ScreeningResult]:
    return await service.get_screening(session, ctx, cfg)


@router.get("/assessment", response_model=Assessment, summary="BMI, BMR, TDEE and body composition")
async def get_assessment(ctx: CurrentUser, session: SessionDep, cfg: ScienceDep) -> Assessment:
    return await service.get_assessment(session, ctx, cfg)


@router.get("/measurements", response_model=Page[Measurement], summary="Body measurements")
async def list_measurements(
    ctx: CurrentUser,
    session: SessionDep,
    cursor: Cursor = None,
    limit: Limit = 50,
    metric: str | None = Query(default=None),
) -> Page[Measurement]:
    items, next_cursor = await service.list_measurements(
        session, ctx, metric=metric, cursor=cursor, limit=limit
    )
    return Page[Measurement](items=items, next_cursor=next_cursor)


@router.put("/measurements", response_model=Measurement, summary="Upsert a measurement for a day")
async def put_measurement(body: Measurement, ctx: CurrentUser, session: SessionDep) -> Measurement:
    return await service.put_measurement(session, ctx, body)


@router.get("/limitations", response_model=Limitations, summary="Injury and joint limitations")
async def get_limitations(ctx: CurrentUser, session: SessionDep) -> Limitations:
    return await service.get_limitations(session, ctx)


@router.put("/limitations", response_model=Limitations, summary="Replace limitations")
async def put_limitations(body: Limitations, ctx: CurrentUser, session: SessionDep) -> Limitations:
    return await service.put_limitations(session, ctx, body)
