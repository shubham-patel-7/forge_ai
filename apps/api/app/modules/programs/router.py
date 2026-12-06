"""Programmes: blocks of weeks made of slot templates, immutable versions."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.common.schemas import Cursor, Limit, Page
from app.deps import CurrentUser, SessionDep, current_user
from app.domain.science_config import ScienceDefaults
from app.modules.programs import service
from app.modules.programs.schemas import (
    GenerateRequest,
    GenerateResponse,
    Program,
    ProgramSummary,
    ProgramVersion,
    ProgramWrite,
)
from app.science import get_science_defaults

router = APIRouter(prefix="/programs", tags=["programs"], dependencies=[Depends(current_user)])
ScienceDep = Annotated[ScienceDefaults, Depends(get_science_defaults)]


@router.get("", response_model=Page[ProgramSummary], summary="My programmes")
async def list_programs(
    ctx: CurrentUser, session: SessionDep, cursor: Cursor = None, limit: Limit = 30
) -> Page[ProgramSummary]:
    items, next_cursor = await service.list_programs(session, ctx.user_id, cursor, limit)
    return Page[ProgramSummary](items=items, next_cursor=next_cursor)


@router.post("", response_model=Program, status_code=201, summary="Create a programme")
async def create_program(
    body: ProgramWrite, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> Program:
    return await service.create(session, ctx.user_id, cfg, body)


@router.post(
    "/generate", response_model=GenerateResponse, status_code=201, summary="Rule-based plan"
)
async def generate_program(
    body: GenerateRequest, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> GenerateResponse:
    return await service.generate_program(session, ctx.user_id, cfg, body)


@router.get("/library", response_model=list[ProgramSummary], summary="Curated block programmes")
async def list_library() -> list[ProgramSummary]:
    return service.list_library()


@router.post(
    "/library/{program_id}/start",
    response_model=Program,
    status_code=201,
    summary="Start a library programme, resolved to my equipment and limitations",
)
async def start_library_program(
    program_id: UUID, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> Program:
    return await service.start_library(session, ctx.user_id, cfg, program_id)


@router.get("/{program_id}", response_model=Program, summary="Programme with its current version")
async def get_program(program_id: UUID, ctx: CurrentUser, session: SessionDep) -> Program:
    return await service.get(session, ctx.user_id, program_id)


@router.patch("/{program_id}", response_model=Program, summary="Edit: creates a new version")
async def edit_program(
    program_id: UUID,
    body: ProgramWrite,
    ctx: CurrentUser,
    session: SessionDep,
    cfg: ScienceDep,
) -> Program:
    return await service.edit(session, ctx.user_id, cfg, program_id, body)


@router.delete("/{program_id}", status_code=204, summary="Archive (history is kept)")
async def delete_program(program_id: UUID, ctx: CurrentUser, session: SessionDep) -> None:
    await service.archive(session, ctx.user_id, program_id)


@router.post("/{program_id}/activate", response_model=Program, summary="Make this the active plan")
async def activate_program(
    program_id: UUID, ctx: CurrentUser, session: SessionDep, cfg: ScienceDep
) -> Program:
    return await service.activate(session, ctx.user_id, cfg, program_id)


@router.get(
    "/{program_id}/versions", response_model=list[ProgramVersion], summary="Version history"
)
async def list_versions(
    program_id: UUID, ctx: CurrentUser, session: SessionDep
) -> list[ProgramVersion]:
    return await service.list_versions(session, ctx.user_id, program_id)


@router.get(
    "/{program_id}/versions/{version_id}", response_model=ProgramVersion, summary="One version"
)
async def get_version(
    program_id: UUID, version_id: UUID, ctx: CurrentUser, session: SessionDep
) -> ProgramVersion:
    return await service.get_version(session, ctx.user_id, program_id, version_id)
