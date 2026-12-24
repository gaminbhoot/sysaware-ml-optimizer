import asyncio
import contextlib
import uvicorn
import os
import sys
from pathlib import Path

# Ensure the backend directory is in sys.path and package context is set for direct execution
if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "sysaware"
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

# Import config values to set them as module attributes
from .api import config
from .api import middleware
from .api.app import app

# Re-expose config as module variables for backwards compatibility / monkeypatching
ENV = config.ENV
IS_PRODUCTION = config.IS_PRODUCTION
IS_DEV = config.IS_DEV
IS_TEST = config.IS_TEST
SYSAWARE_BIND = config.SYSAWARE_BIND
SYSAWARE_API_KEY = config.SYSAWARE_API_KEY
SYSAWARE_ADMIN_KEY = config.SYSAWARE_ADMIN_KEY

AUTOTUNE_STREAM_TIMEOUT = config.AUTOTUNE_STREAM_TIMEOUT
DIAGNOSTIC_STREAM_TIMEOUT = config.DIAGNOSTIC_STREAM_TIMEOUT
RUNNER_TUNE_STREAM_TIMEOUT = config.RUNNER_TUNE_STREAM_TIMEOUT
CHAT_STREAM_TIMEOUT = config.CHAT_STREAM_TIMEOUT

MAX_PAYLOAD_SIZES = config.MAX_PAYLOAD_SIZES
DEFAULT_MAX_PAYLOAD_SIZE = config.DEFAULT_MAX_PAYLOAD_SIZE

broker = middleware.broker


class _HttpsServer(uvicorn.Server):
    """Leaves Ctrl+C to the main server, which then stops this one."""
    def capture_signals(self):
        return contextlib.nullcontext()


async def serve(http: uvicorn.Config, https: uvicorn.Config | None = None) -> None:
    """Run both servers in one event loop, because the app's queues belong to a single loop."""
    main = uvicorn.Server(http)
    if https is None:
        return await main.serve()
    secure = _HttpsServer(https)

    async def serve_secure():
        while not main.started and not secure.should_exit:
            await asyncio.sleep(0.05)
        if not secure.should_exit:
            await secure.serve()

    task = asyncio.create_task(serve_secure())
    try:
        await main.serve()
    finally:
        secure.should_exit = True
        await task


if __name__ == "__main__":
    import socket
    try:
        hostname = socket.gethostname()
        local_ip = socket.gethostbyname(hostname)
    except:
        local_ip = "0.0.0.0"
    
    print(f"\n" + "="*50)
    print(f"SYSAWARE ML OPTIMIZER SERVER ACTIVE")
    print(f"Local Access:   http://localhost:8000")
    print(f"Network Access: http://{local_ip}:8000")
    https_config = None
    if config.SYSAWARE_HTTPS:
        from .infrastructure import discovery, tls
        address = discovery._pick_lan_ipv4() or "127.0.0.1"
        cert, key = tls.ensure_certificate(config.PROJECT_ROOT / "data" / "tls", address)
        # The main server already runs the app's startup and shutdown steps.
        https_config = uvicorn.Config(app, host=SYSAWARE_BIND, port=config.HTTPS_PORT, log_level="info",
                                      lifespan="off", ssl_certfile=cert, ssl_keyfile=key)
        print(f"Secure Access:  https://{address}:{config.HTTPS_PORT}")
    print(f"UDP Discovery:  Port 8001")
    print("="*50)
    print("TIP: For LM Studio sync, ensure 'Local Server' is ON.")
    print("TIP: If telemetry fails, check firewall for Port 8000 (TCP) and 8001 (UDP).")
    print("="*50 + "\n")
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(serve(uvicorn.Config(app, host=SYSAWARE_BIND, port=8000, log_level="info"), https_config))
