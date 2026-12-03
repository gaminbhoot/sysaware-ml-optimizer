import json
from contextlib import aclosing
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..schemas import (
    BaselineRequest,
    StrategyRequest,
    AutotuneRequest,
    DiagnosticRequest,
    RuntimeTuneRequest,
    InferenceEstimateRequest,
)
from ..helpers import (
    validate_model_path_and_load,
    validate_host_and_port,
    handle_api_exception,
)
from ..middleware import model_concurrency
from ..services import optimize as optimize_svc
from .. import config

router = APIRouter(prefix="/api")

@router.post("/optimize/baseline", deprecated=True)
async def estimate_baseline(req: BaselineRequest):
    validate_model_path_and_load(req.model_path, False)
    if not await model_concurrency.acquire():
        raise HTTPException(status_code=503, detail="Server is busy. Max concurrent model tasks reached.")
    try:
        return await optimize_svc.estimate_baseline(req.model_path, req.system_profile)
    except Exception as e:
        handle_api_exception(e)
    finally:
        await model_concurrency.release()

@router.post("/optimize/strategy")
async def generate_strategy(req: StrategyRequest):
    try:
        return await optimize_svc.generate_strategy(req.system_profile, req.goal, req.model_analysis)
    except Exception as e:
        handle_api_exception(e)

@router.post("/optimize/autotune", deprecated=True)
async def autotune_endpoint(req: AutotuneRequest):
    validate_model_path_and_load(req.model_path, req.unsafe_load)
    if not await model_concurrency.acquire():
        raise HTTPException(status_code=503, detail="Server is busy. Max concurrent model tasks reached.")
    try:
        return await optimize_svc.autotune_endpoint(req.model_path, req.unsafe_load, req.system_profile, req.goal)
    except Exception as e:
        handle_api_exception(e)
    finally:
        await model_concurrency.release()

@router.post("/optimize/autotune/stream")
async def autotune_stream_endpoint(req: AutotuneRequest):
    validate_model_path_and_load(req.model_path, req.unsafe_load)
    if not await model_concurrency.acquire():
        raise HTTPException(status_code=503, detail="Server is busy. Max concurrent model tasks reached.")
    
    async def event_generator():
        is_production = getattr(config, "IS_PRODUCTION", False)
        timeout = getattr(config, "AUTOTUNE_STREAM_TIMEOUT", config.AUTOTUNE_STREAM_TIMEOUT)
        try:
            async for update in optimize_svc.autotune_stream(req.model_path, req.unsafe_load, req.system_profile, req.goal, timeout):
                if isinstance(update, dict) and "detail" in update and update.get("status") == "error":
                    detail = update["detail"]
                    if is_production and "timed out" not in detail:
                        detail = "An error occurred during autotuning"
                    yield f"data: {json.dumps({'status': 'error', 'detail': detail})}\n\n"
                else:
                    yield f"data: {json.dumps(update)}\n\n"
        finally:
            await model_concurrency.release()

    return StreamingResponse(event_generator(), media_type="text/event-stream")

@router.post("/diagnose/custom/stream")
async def diagnose_custom_stream(req: DiagnosticRequest):
    validate_model_path_and_load(req.model_path, req.unsafe_load)
    if not await model_concurrency.acquire():
        raise HTTPException(status_code=503, detail="Server is busy. Max concurrent model tasks reached.")
    
    async def event_generator():
        is_production = getattr(config, "IS_PRODUCTION", False)
        timeout = getattr(config, "DIAGNOSTIC_STREAM_TIMEOUT", config.DIAGNOSTIC_STREAM_TIMEOUT)
        try:
            async for update in optimize_svc.diagnose_stream(req.model_path, req.unsafe_load, timeout):
                if isinstance(update, dict) and "detail" in update and update.get("status") == "error":
                    detail = update["detail"]
                    if is_production and "timed out" not in detail:
                        detail = "An error occurred during diagnostics"
                    yield f"data: {json.dumps({'status': 'error', 'detail': detail})}\n\n"
                else:
                    yield f"data: {json.dumps(update)}\n\n"
        finally:
            await model_concurrency.release()
            
    return StreamingResponse(event_generator(), media_type="text/event-stream")

@router.post("/tune/runtime/stream")
async def tune_runtime_stream(req: RuntimeTuneRequest):
    source = req.source.lower().replace(" ", "")
    if source == "lms":
        source = "lmstudio"
    if source not in {"lmstudio", "ollama", "local"}:
        raise HTTPException(status_code=400, detail="Select LM Studio or Ollama to run a runtime benchmark.")
    port = req.port if req.port is not None else (11434 if source == "ollama" else 1234)
    validate_host_and_port(req.host, port)
    if not await model_concurrency.acquire():
        raise HTTPException(status_code=503, detail="Server is busy. Max concurrent model tasks reached.")

    async def event_generator():
        updates = optimize_svc.tune_runtime_stream(
            req.model_id, source, req.system_profile, config.RUNNER_TUNE_STREAM_TIMEOUT, req.host, port
        )
        try:
            async with aclosing(updates):
                async for update in updates:
                    if (
                        config.IS_PRODUCTION and update.get("status") == "error"
                        and "timed out" not in update["detail"]
                        and update.get("code") != "runtime_unavailable"
                    ):
                        update = {"status": "error", "detail": "An error occurred during runtime tuning"}
                    yield f"data: {json.dumps(update)}\n\n"
        finally:
            await model_concurrency.release()
    return StreamingResponse(event_generator(), media_type="text/event-stream")

@router.post("/estimate/inference", deprecated=True)
async def estimate_inference(req: InferenceEstimateRequest):
    try:
        return await optimize_svc.estimate_inference(req.hardware_specs, req.model_metadata)
    except Exception as e:
        handle_api_exception(e)
