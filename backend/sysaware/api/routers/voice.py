import anyio
from fastapi import APIRouter, UploadFile, File, HTTPException
from ..services import voice as voice_svc
from ..helpers import handle_api_exception

router = APIRouter(prefix="/api")

@router.post("/transcribe")
async def transcribe_audio(file: UploadFile = File(...)):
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
    except voice_svc.SpeechModelUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        handle_api_exception(e)

@router.get("/transcribe/health")
async def transcribe_health():
    try:
        await anyio.to_thread.run_sync(voice_svc._load_pipeline)
        return {"status": "ready", "model": voice_svc.MODEL_ID}
    except voice_svc.SpeechModelUnavailable as e:
        return {"status": "unavailable", "detail": str(e)}
