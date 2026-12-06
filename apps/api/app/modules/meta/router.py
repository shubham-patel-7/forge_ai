"""Health, attribution and the sync change feed."""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select

from app.common.schemas import ApiModel, Cursor
from app.config import Settings, get_settings
from app.db.models import DataSource as DataSourceRow
from app.deps import SessionDep, current_user
from app.errors import planned

health_router = APIRouter(tags=["meta"])
public = APIRouter(tags=["meta"])
router = APIRouter(tags=["meta"], dependencies=[Depends(current_user)])


class Health(ApiModel):
    status: Literal["ok"]
    service: Literal["forge-api"]
    version: str
    environment: str
    coach_enabled: bool
    server_time: datetime


class DataSource(ApiModel):
    name: str
    licence: str
    licence_url: str | None
    attribution_text: str


class ChangeFeed(ApiModel):
    changes: list[dict[str, Any]] = Field(description="Rows changed since the cursor, by resource")
    next_cursor: str
    has_more: bool


@health_router.get("/health", response_model=Health, summary="Liveness")
async def health(settings: Settings = Depends(get_settings)) -> Health:
    return Health(
        status="ok",
        service="forge-api",
        version=settings.version,
        environment=settings.environment,
        coach_enabled=settings.coach_enabled,
        server_time=datetime.now().astimezone(),
    )


@public.get("/data-sources", response_model=list[DataSource], summary="Licences and attribution")
async def data_sources(session: SessionDep) -> list[DataSource]:
    rows = (await session.execute(select(DataSourceRow).order_by(DataSourceRow.name))).scalars()
    return [
        DataSource(
            name=r.name,
            licence=r.licence,
            licence_url=r.licence_url,
            attribution_text=r.attribution_text,
        )
        for r in rows
    ]


@router.get(
    "/sync/changes", response_model=ChangeFeed, summary="Pull changes made on other devices"
)
async def sync_changes(cursor: Cursor = None) -> ChangeFeed:
    planned("M9")
