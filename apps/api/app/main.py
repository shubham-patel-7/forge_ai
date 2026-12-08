"""FORGE AI API. One deployable; modules are wired here and nowhere else (ADR 0001)."""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute

from app.config import get_settings
from app.db.session import get_engine
from app.errors import ERROR_RESPONSES, install_error_handlers
from app.modules.auth import router as auth
from app.modules.coach import router as coach
from app.modules.equipment import router as equipment
from app.modules.exercises import router as exercises
from app.modules.foods import router as foods
from app.modules.meta import router as meta
from app.modules.nutrition import router as nutrition
from app.modules.profiles import router as profiles
from app.modules.programs import router as programs
from app.modules.progression import router as progression
from app.modules.recovery import router as recovery
from app.modules.workouts import router as workouts
from app.ratelimit import get_rate_limiter

API_PREFIX = "/api/v1"

# Routes that may be called without an access token. Everything else must require one;
# tests/unit/test_contract.py enforces this list.
PUBLIC_PATHS = frozenset(
    {
        "/health",
        f"{API_PREFIX}/auth/register",
        f"{API_PREFIX}/auth/login",
        f"{API_PREFIX}/auth/refresh",
        f"{API_PREFIX}/data-sources",
    }
)


def _operation_id(route: APIRoute) -> str:
    # e.g. "nutrition_set_goal". Stable names keep the generated client stable.
    tag = str(route.tags[0]) if route.tags else "root"
    return f"{tag}_{route.name}"


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await get_rate_limiter().close()
    await get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    # No public API map in production (security review R1); docs/openapi.json is the contract.
    hide_docs = settings.environment == "production"
    app = FastAPI(
        docs_url=None if hide_docs else "/docs",
        redoc_url=None if hide_docs else "/redoc",
        openapi_url=None if hide_docs else "/openapi.json",
        lifespan=_lifespan,
        title="FORGE AI API",
        version=settings.version,
        description=("Contract for the FORGE AI mobile app. All quantities are metric."),
        generate_unique_id_function=_operation_id,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = rid
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response

    install_error_handlers(app)
    app.include_router(meta.health_router)

    v1 = APIRouter(prefix=API_PREFIX, responses=ERROR_RESPONSES)
    for r in (
        auth.public,
        auth.router,
        profiles.router,
        exercises.router,
        equipment.router,
        programs.router,
        workouts.router,
        progression.router,
        nutrition.router,
        foods.router,
        recovery.router,
        coach.router,
        meta.public,
        meta.router,
    ):
        v1.include_router(r)
    app.include_router(v1)
    return app


app = create_app()
