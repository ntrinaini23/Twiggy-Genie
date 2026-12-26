import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import BACKEND_DIR, PROJECT_ROOT, get_settings
from app.database import SessionLocal, init_db
from app.seed.seed_db import seed_database
from app.mcp_server import (
    MCPDispatchMiddleware,
    get_mcp_streamable_http_app,
    mcp_session_lifespan,
)
from app.routers.admin import router as admin_router
from app.routers.auth import router as auth_router
from app.routers.cart import router as cart_router
from app.routers.catalog import router as catalog_router
from app.routers.genie import router as genie_router
from app.routers.invitations import router as invitations_router
from app.routers.orders import router as orders_router
from app.routers.profile import router as profile_router
from app.routers.restaurant_owner import router as restaurant_owner_router
from app.services.order_simulator import run_order_simulator_loop

settings = get_settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
    """Initialize DB tables, seed dataset idempotently, run MCP, and start the order simulator."""
    init_db()
    session_factory = getattr(fastapi_app.state, "db_session_factory", SessionLocal)
    try:
        with session_factory() as db:
            report = seed_database(db, dataset_dir=None, fmt="auto")
        logger.info("\n%s", report.format_text())
    except Exception:
        logger.exception("Automatic dataset seeding failed during application startup.")
        raise
    simulator_task: asyncio.Task[None] | None = None
    is_dev_env = settings.app_env.strip().lower() in {"development", "dev"}
    if settings.order_simulator_enabled and is_dev_env:
        session_factory = getattr(fastapi_app.state, "db_session_factory", SessionLocal)
        simulator_task = asyncio.create_task(
            run_order_simulator_loop(
                session_factory,
                interval_seconds=settings.order_simulator_interval_seconds,
            )
        )
    async with mcp_session_lifespan():
        try:
            yield
        finally:
            if simulator_task is not None:
                simulator_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await simulator_task


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(
    MCPDispatchMiddleware,
    mcp_app_provider=get_mcp_streamable_http_app,
    session_factory_provider=lambda: getattr(app.state, "db_session_factory", SessionLocal),
)
# CORSMiddleware added last so it runs outermost (handles OPTIONS preflight on /mcp too).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(admin_router)
app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(catalog_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(restaurant_owner_router)
app.include_router(invitations_router)
app.include_router(genie_router)

_uploads_dir = BACKEND_DIR / "uploads"
_uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(_uploads_dir)), name="uploads")


@app.get("/api/health", tags=["health"])
def health_check() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name}


_RESERVED_SPA_PREFIXES = ("/api", "/mcp", "/uploads", "/assets", "/docs", "/redoc", "/openapi.json")
_FRONTEND_DIST_DIR = (PROJECT_ROOT / "frontend" / "dist").resolve()
_FRONTEND_ASSETS_DIR = _FRONTEND_DIST_DIR / "assets"
_FRONTEND_INDEX_FILE = _FRONTEND_DIST_DIR / "index.html"


def _is_reserved_backend_path(path: str) -> bool:
    for prefix in _RESERVED_SPA_PREFIXES:
        if path == prefix or path.startswith(f"{prefix}/"):
            return True
    return False


if _FRONTEND_DIST_DIR.is_dir() and _FRONTEND_INDEX_FILE.is_file():
    if _FRONTEND_ASSETS_DIR.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_FRONTEND_ASSETS_DIR)), name="frontend-assets")

    @app.get("/", include_in_schema=False)
    def serve_frontend_index() -> FileResponse:
        return FileResponse(_FRONTEND_INDEX_FILE)


@app.exception_handler(StarletteHTTPException)
async def spa_fallback_exception_handler(request: Request, exc: StarletteHTTPException):
    """Serve built React SPA for unknown frontend GET/HEAD routes while preserving backend 404s."""
    if (
        exc.status_code == 404
        and request.method in {"GET", "HEAD"}
        and _FRONTEND_INDEX_FILE.is_file()
        and not _is_reserved_backend_path(request.url.path)
    ):
        rel = request.url.path.lstrip("/")
        if rel:
            candidate = (_FRONTEND_DIST_DIR / rel).resolve()
            if not candidate.is_relative_to(_FRONTEND_DIST_DIR):
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            if candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(_FRONTEND_INDEX_FILE)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)
