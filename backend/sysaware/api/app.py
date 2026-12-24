import os
import asyncio
import anyio
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager, suppress
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from .config import (
    CORS_ORIGINS,
    CORS_ALLOW_ORIGIN_REGEX,
    MAX_PAYLOAD_SIZES,
    DEFAULT_MAX_PAYLOAD_SIZE,
    PROJECT_ROOT,
    SYSAWARE_BIND,
)
from .middleware import (
    LimitUploadSizeMiddleware,
    security_middleware,
)
from .routers import (
    health,
    system,
    models,
    optimize,
    runtimes,
    telemetry,
    prompt,
    voice,
)
from .services import telemetry as telemetry_service
from sysaware.infrastructure import store
from sysaware.infrastructure import discovery as discovery
from sysaware.infrastructure.logging_utils import get_logger
from sysaware.infrastructure import system_profiler as sp

logger = get_logger("sysaware.api.app")

# --- Background Tasks ---
async def server_heartbeat_task():
    """Periodically sends a heartbeat for the machine running the server."""
    machine_id = f"{os.uname().nodename}_{os.uname().sysname}" if hasattr(os, "uname") else f"{os.environ.get('COMPUTERNAME', 'server')}_windows"
    machine_id += "_local_server"
    
    # Simple profile for the server node
    profile = dict(await anyio.to_thread.run_sync(sp.get_system_profile))
    
    while True:
        try:
            await telemetry_service.update_heartbeat(machine_id, profile, "idle")
        except Exception as e:
            logger.error(f"Error in server heartbeat: {e}")
        await asyncio.sleep(30)

# --- Lifecycle ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handles startup and shutdown events."""
    # Initialize DB with diagnostics
    try:
        await anyio.to_thread.run_sync(store.init_db)
    except Exception as e:
        logger.error(f"DB init failed: {e}")
        try:
            await anyio.to_thread.run_sync(store.init_db)
            logger.info("DB init retry succeeded")
        except Exception as e2:
            logger.error(f"DB init retry failed: {e2}")
    diag = await anyio.to_thread.run_sync(store.get_db_diagnostics)
    logger.info(f"DB ready: path={diag['db_path']} exists={diag['exists']} size={diag['size_bytes']} tables={diag['tables']} fleet_count={diag['fleet_count']}")
    heartbeat = asyncio.create_task(server_heartbeat_task())
    if SYSAWARE_BIND.strip().lower() not in {"127.0.0.1", "localhost", "::1"}:
        try:
            discovery.start_beacon(api_port=8000)
        except Exception as e:
            logger.warning(f"Discovery beacon start failed: {e}")
    try:
        yield
    finally:
        heartbeat.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat

app = FastAPI(title="SysAware ML Optimizer API", lifespan=lifespan)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ALLOW_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
import logging as _logging
_logging.getLogger("sysaware.api.app").info(f"CORS origins: {CORS_ORIGINS} regex={CORS_ALLOW_ORIGIN_REGEX}")

# Request Payload Size Limit Middleware
app.add_middleware(
    LimitUploadSizeMiddleware,
    max_payload_sizes=MAX_PAYLOAD_SIZES,
    default_max_size=DEFAULT_MAX_PAYLOAD_SIZE,
)

# Custom Security Middleware (Rate limits, auth)
app.middleware("http")(security_middleware)

# Register Routers
app.include_router(health.router)
app.include_router(system.router)
app.include_router(models.router)
app.include_router(optimize.router)
app.include_router(runtimes.router)
app.include_router(telemetry.router)
app.include_router(prompt.router)
app.include_router(voice.router)

@app.exception_handler(RequestValidationError)
async def request_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default handler echoes the rejected input, which fails to encode when it is NaN.
    detail = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})

# --- Serve React Frontend ---
class FrontendFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or path.split("/", 1)[0] in {"api", "assets"}:
                raise
            if Path(path).suffix or "text/html" not in Headers(scope=scope).get("accept", ""):
                raise
            return await super().get_response("index.html", scope)


frontend_dir = PROJECT_ROOT / "frontend" / "dist"
if frontend_dir.exists():
    app.mount("/", FrontendFiles(directory=frontend_dir, html=True), name="frontend")
else:
    @app.get("/")
    async def index():
        return {
            "message": "API is running. However, the React frontend is not built yet.",
            "instructions": "Navigate to /frontend and run 'npm install' then 'npm run build'."
        }
