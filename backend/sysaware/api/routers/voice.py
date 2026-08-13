from fastapi import APIRouter, UploadFile, File, HTTPException, Request
from ..services import voice as voice_svc
from ..helpers import handle_api_exception
from sysaware.infrastructure.logging_utils import get_logger

logger = get_logger("sysaware.api.routers.voice")

router = APIRouter(prefix="/api")

@router.post("/transcribe")
async def transcribe_audio(request: Request, file: UploadFile = File(...)):
    # Validate content type loosely — frontend sends audio/wav or audio/webm
    try:
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Empty audio")
        result = await voice_svc.transcribe_upload(data, file.filename or "audio.wav")
        return result
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Map model-not-ready to 503 so frontend can fallback gracefully
        msg = str(e)
        if "pipeline" in msg.lower() or "whisper" in msg.lower() or "model" in msg.lower():
            logger.error(f"Transcribe model error: {e}")
            handle_api_exception(e)
        handle_api_exception(e)

@router.get("/transcribe/health")
async def transcribe_health():
    try:
        from ..services.voice import _load_pipeline
        _load_pipeline()
        return {"status": "ready", "model": "openai/whisper-tiny.en"}
    except Exception as e:
        return {"status": "unavailable", "detail": str(e)[:300]}
