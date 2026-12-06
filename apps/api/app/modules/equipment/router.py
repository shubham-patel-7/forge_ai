"""Equipment master list, the user's equipment and (M4) daily overrides.

M2 stores yes or no, which is all the planner needs. The five states arrive in M4.
"""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import delete, select

from app.common.schemas import ApiModel
from app.db.models import Equipment, UserEquipment
from app.deps import CurrentUser, SessionDep, current_user
from app.errors import ApiError, planned

router = APIRouter(prefix="/equipment", tags=["equipment"], dependencies=[Depends(current_user)])


class EquipmentItem(ApiModel):
    id: UUID
    slug: str
    name: str
    category: str


class UserEquipmentEntry(ApiModel):
    equipment_id: UUID
    state: str = Field(description="One of the five availability states in product spec §8")
    inventory: dict[str, list[float]] | None = Field(
        default=None, description="e.g. plates_kg, dumbbell_pairs_kg: used for real load steps"
    )


class EquipmentProfile(ApiModel):
    items: list[UserEquipmentEntry]


class EquipmentOverrides(ApiModel):
    local_date: date
    workout_session_id: UUID | None = None
    not_accessible: list[UUID]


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
    if any(item.state != "available" for item in wanted.values()):
        raise ApiError(422, "unsupported_state", "Only the state `available` exists until M4.")
    known = set(
        (
            await session.execute(select(Equipment.id).where(Equipment.id.in_(list(wanted))))
        ).scalars()
    )
    if set(wanted) - known:
        raise ApiError(422, "unknown_equipment", "Unknown equipment id.")
    await session.execute(delete(UserEquipment).where(UserEquipment.user_id == ctx.user_id))
    session.add_all(
        UserEquipment(user_id=ctx.user_id, equipment_id=key, inventory=item.inventory)
        for key, item in wanted.items()
    )
    await session.commit()
    return await get_profile(ctx, session)


@router.put("/overrides", response_model=EquipmentOverrides, summary="Not accessible today")
async def put_overrides(body: EquipmentOverrides) -> EquipmentOverrides:
    planned("M4")
