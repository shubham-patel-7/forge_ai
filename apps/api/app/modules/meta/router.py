"""Health, attribution and the sync change feed."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import select

from app.common.schemas import ApiModel, Cursor
from app.config import Settings, get_settings
from app.db.models import DataSource as DataSourceRow
from app.deps import CurrentUser, SessionDep, current_user
from app.errors import ApiError
from app.sync import changes_since

FeedLimit = Annotated[int, Query(ge=1, le=200)]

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


class Change(ApiModel):
    resource: Literal["workout_session", "food_log", "weight_log", "recovery_log"]
    id: UUID | None = Field(description="The changed row; refetch it (gone means it was deleted)")
    local_date: date | None = Field(description="The day the change belongs to, when it has one")


class ChangeFeed(ApiModel):
    changes: list[Change] = Field(description="What changed since the cursor, oldest first")
    next_cursor: str | None = Field(description="Pass back as `cursor`; same when nothing is new")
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
async def sync_changes(
    session: SessionDep, user: CurrentUser, cursor: Cursor = None, limit: FeedLimit = 200
) -> ChangeFeed:
    try:
        after = UUID(cursor) if cursor else None
    except ValueError:
        raise ApiError(422, "invalid_cursor", "The cursor is not valid.") from None
    rows, more = await changes_since(session, user.user_id, after, limit)
    return ChangeFeed(
        changes=[
            Change(resource=r.resource, id=r.resource_id, local_date=r.local_date) for r in rows
        ],
        next_cursor=str(rows[-1].id) if rows else cursor,
        has_more=more,
    )
