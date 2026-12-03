import os
import time
import json
import asyncio
from contextlib import closing
from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.concurrency import iterate_in_threadpool
from .config import (
    ALLOWED_MODEL_DIRS,
    ALLOWED_PROXIES,
    SYSAWARE_ALLOW_UNSAFE_LOAD,
    IS_PRODUCTION,
)
from sysaware.infrastructure.logging_utils import get_logger
from ..infrastructure.model_loader import is_path_allowed, load_model_from_path
from ..infrastructure.clients import RuntimeConnectionError

logger = get_logger("sysaware.api.helpers")

def validate_model_path_and_load(model_path: str, unsafe_load: bool = False):
    if not is_path_allowed(model_path):
        raise HTTPException(status_code=400, detail="Access denied: Model path is outside configured model directories.")
    if unsafe_load and not SYSAWARE_ALLOW_UNSAFE_LOAD:
        raise HTTPException(status_code=400, detail="Unsafe model loading is disabled on this server.")

def validate_host_and_port(host: str, port: int):
    if not 1 <= port <= 65535:
        raise HTTPException(status_code=400, detail="Port must be between 1 and 65535.")
    host_clean = host.strip().lower()
    if host_clean in ALLOWED_PROXIES:
        return
    if host_clean == "localhost":
        return
    import ipaddress
    try:
        ip = ipaddress.ip_address(host_clean)
        if ip.is_loopback:
            return
    except ValueError:
        pass
    raise HTTPException(status_code=400, detail=f"Access denied: Host '{host}' is not in the proxy allowlist.")

def handle_api_exception(e: Exception):
    logger.exception(f"API Exception: {e}")
    if isinstance(e, HTTPException):
        raise e
    if isinstance(e, RuntimeConnectionError):
        raise HTTPException(status_code=502, detail=str(e))
    import sysaware.server as server
    is_production = getattr(server, "IS_PRODUCTION", IS_PRODUCTION)
    if is_production:
        raise HTTPException(status_code=500, detail="An internal server error occurred.")
    else:
        raise HTTPException(status_code=500, detail=str(e))

def worker_wrapper(func_name, args, queue):
    """
    Subprocess worker target. Resolves func_name to the actual helper function,
    runs the generator, puts its items into queue, and handles errors.
    """
    try:
        if func_name == "autotune_worker":
            func = autotune_worker
        elif func_name == "diagnose_worker":
            func = diagnose_worker
        elif func_name == "tune_runtime_worker":
            func = tune_runtime_worker
        elif func_name == "benchmark_runtime_worker":
            func = benchmark_runtime_worker
        elif func_name == "chat_worker":
            func = chat_worker
        else:
            raise ValueError(f"Unknown worker function: {func_name}")

        gen = func(*args)
        for item in gen:
            queue.put(("next", item))
        queue.put(("done", None))
    except Exception as e:
        queue.put(("error", str(e)))

def autotune_worker(model_path, unsafe_load, system_profile, goal):
    model_obj = load_model_from_path(model_path, unsafe_load)
    import sysaware.core.autotuner as at
    return at.autotune_generator(model_obj, system_profile, goal)

def diagnose_worker(model_path, unsafe_load):
    model_obj = load_model_from_path(model_path, unsafe_load)
    import sysaware.core.diagnostic as diag
    return diag.diagnostic_generator(model_obj)

def tune_runtime_worker(model_id, source, system_profile):
    import sysaware.core.tuner as tuner
    return tuner.runtime_tune_generator(model_id, source, system_profile)

def benchmark_runtime_worker(model_id: str, runtime: str, host: str, port: int):
    from functools import partial
    from sysaware.core.tuner import runtime_benchmark_generator
    from sysaware.infrastructure.clients.benchmark import completion_token_count

    return runtime_benchmark_generator(
        model_id, partial(completion_token_count, model_id, runtime, host, port)
    )

def chat_worker(port, host, messages, model_id, runtime=None):
    import sysaware.infrastructure.clients.ollama as ollama
    import sysaware.infrastructure.clients.lmstudio as lms
    if runtime == "ollama" or (runtime is None and port == 11434):
        client = ollama.OllamaClient(host=host, port=port)
    else:
        client = lms.LMStudioClient(host=host, port=port)
    return client.chat_stream(messages, model_id)

async def run_generator_in_process(timeout_seconds, func_name, args):
    import multiprocessing
    import anyio
    from queue import Empty

    # Keep the synchronous runtime reads off the API event loop.
    if func_name == "chat_worker":
        deadline = time.monotonic() + timeout_seconds
        try:
            with closing(chat_worker(*args)) as gen:
                async for item in iterate_in_threadpool(gen):
                    if time.monotonic() > deadline:
                        yield {"status": "error", "detail": "Job execution timed out", "error": "Job execution timed out"}
                        return
                    yield item
        except Exception as e:
            yield {"status": "error", "detail": str(e), "error": str(e)}
        return
    
    ctx = multiprocessing.get_context("spawn")
    queue = ctx.Queue()
    process = ctx.Process(target=worker_wrapper, args=(func_name, args, queue))
    process.start()
    
    start_time = time.monotonic()
    try:
        while True:
            remaining = timeout_seconds - (time.monotonic() - start_time)
            if remaining <= 0:
                raise TimeoutError()
            
            # Read from queue in a thread pool to avoid blocking the main event loop
            def read_queue():
                try:
                    return queue.get(timeout=min(0.25, remaining))
                except Empty:
                    return None
            
            res = await anyio.to_thread.run_sync(read_queue)
            if res is None:
                if not process.is_alive():
                    if process.exitcode != 0:
                        raise RuntimeError(f"Worker process exited with code {process.exitcode}")
                    break
                continue
                
            status, value = res
            if status == "next":
                yield value
            elif status == "done":
                break
            elif status == "error":
                raise RuntimeError(value)
    except TimeoutError:
        yield {"status": "error", "detail": "Job execution timed out", "error": "Job execution timed out"}
    except Exception as e:
        yield {"status": "error", "detail": str(e), "error": str(e)}
    finally:
        if process.is_alive():
            process.kill()
        process.join(timeout=1.0)
        queue.close()
