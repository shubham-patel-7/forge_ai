"""Equipment master list, the user's equipment with its availability, and daily overrides."""

from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import delete, select

from app.common.schemas import ApiModel
from app.db.models import Equipment, UserEquipment
from app.deps import CurrentUser, SessionDep, current_user
from app.modules.equipment import service

router = APIRouter(prefix="/equipment", tags=["equipment"], dependencies=[Depends(current_user)])

EquipmentState = Literal["available", "limited", "busy", "occasional", "unavailable"]


class EquipmentItem(ApiModel):
    id: UUID
    slug: str
    name: str
    category: str


class UserEquipmentEntry(ApiModel):
    equipment_id: UUID
    state: EquipmentState = Field(
        default="available",
        description=(
            "available: use freely. limited: light or narrow load range. busy: shared and often"
            " taken. occasional: only some days, so plans do not rely on it. unavailable: no."
        ),
    )
    inventory: dict[str, list[float]] | None = Field(
        default=None, description="e.g. plates_kg, dumbbell_pairs_kg: used for real load steps"
    )


class EquipmentProfile(ApiModel):
    items: list[UserEquipmentEntry]


class EquipmentOverrides(ApiModel):
    local_date: date
    workout_session_id: UUID | None = None
    not_accessible: list[UUID] = Field(max_length=50)


@router.get("", response_model=list[EquipmentItem], summary="Equipment master list")
async def list_equipment(session: SessionDep) -> list[EquipmentItem]:
    rows = (await session.execute(select(Equipment).order_by(Equipment.name))).scalars()
    return [EquipmentItem(id=r.id, slug=r.slug, name=r.name, category=r.category) for r in rows]


@router.get("/profile", response_model=EquipmentProfile, summary="My equipment")
async def get_profile(ctx: CurrentUser, session: SessionDep) -> EquipmentProfile:
    rows = await session.execute(
        select(UserEquipment)
        .where(UserEquipment.user_id == ctx.user_id)
        .order_by(UserEquipment.equipment_id)
    )
    return EquipmentProfile(
        items=[
            UserEquipmentEntry(equipment_id=r.equipment_id, state=r.state, inventory=r.inventory)
            for r in rows.scalars()
        ]
    )


@router.put("/profile", response_model=EquipmentProfile, summary="Replace my equipment")
async def put_profile(
    body: EquipmentProfile, ctx: CurrentUser, session: SessionDep
) -> EquipmentProfile:
    wanted = {item.equipment_id: item for item in body.items}
    await service.ids_for(session, wanted)
    await session.execute(delete(UserEquipment).where(UserEquipment.user_id == ctx.user_id))
    session.add_all(
        UserEquipment(
            user_id=ctx.user_id, equipment_id=key, state=item.state, inventory=item.inventory
        )
        for key, item in wanted.items()
    )
    await session.commit()
    return await get_profile(ctx, session)


@router.put("/overrides", response_model=EquipmentOverrides, summary="Not accessible today")
async def put_overrides(
    body: EquipmentOverrides, ctx: CurrentUser, session: SessionDep
) -> EquipmentOverrides:
    saved = await service.put_overrides(
        session, ctx.user_id, body.local_date, body.workout_session_id, body.not_accessible
    )
    return body.model_copy(update={"not_accessible": saved})
