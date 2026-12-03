import os
import asyncio
import anyio
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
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
    profile = sp.get_system_profile()
    
    while True:
        try:
            # We call the store directly since we're in the same process
            await anyio.to_thread.run_sync(store.update_heartbeat, machine_id, profile, "idle")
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
    # Start background tasks
    asyncio.create_task(server_heartbeat_task())
    # Start UDP Discovery Beacon on port 8000
    try:
        discovery.start_beacon(api_port=8000)
        from sysaware.infrastructure.discovery import _pick_lan_ipv4
        import psutil, socket
        lan_ip = _pick_lan_ipv4()
        if lan_ip:
            # find broadcast for lan_ip
            bcast = None
            for _, addrs in psutil.net_if_addrs().items():
                for a in addrs:
                    if a.family == socket.AF_INET and a.address == lan_ip:
                        bcast = a.broadcast
                        break
            logger.info(f"Discovery beacon: {lan_ip} -> {bcast or '<broadcast>'}:8001 (api 8000)")
        else:
            logger.warning("Discovery beacon: no LAN IPv4 found; using default route for broadcast :8001")
    except Exception as e:
        logger.warning(f"Discovery beacon start failed: {e}")
    yield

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
