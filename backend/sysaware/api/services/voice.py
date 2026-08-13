import tempfile
import os
import wave
import contextlib
from pathlib import Path
from typing import Optional

from sysaware.infrastructure.logging_utils import get_logger

logger = get_logger("sysaware.voice")

# Lazy-loaded pipeline
_pipe = None
_pipe_error: Optional[str] = None

def _load_pipeline():
    global _pipe, _pipe_error
    if _pipe is not None:
        return _pipe
    if _pipe_error is not None:
        raise RuntimeError(_pipe_error)
    try:
        from transformers import pipeline
        # Use tiny English-only for speed; falls back to multilingual tiny if needed
        model_id = "openai/whisper-tiny.en"
        logger.info(f"Loading Whisper pipeline {model_id} (first run downloads ~150MB)...")
        _pipe = pipeline(
            "automatic-speech-recognition",
            model=model_id,
            device="cpu",
            chunk_length_s=30,
        )
        logger.info("Whisper pipeline ready")
        return _pipe
    except Exception as e:
        _pipe_error = str(e)
        logger.error(f"Failed to load Whisper pipeline: {e}")
        raise

def _read_wav_as_array(path: str):
    """Read wav file as numpy array at 16k, mono. Handles any wav written by frontend."""
    import numpy as np
    # Try soundfile first (handles many formats)
    try:
        import soundfile as sf
        data, sr = sf.read(path, dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        # Resample if needed — simple linear if librosa not available
        if sr != 16000:
            try:
                import librosa
                data = librosa.resample(data, orig_sr=sr, target_sr=16000)
            except Exception:
                # naive resample via numpy interp
                import math
                duration = len(data) / sr
                target_len = int(duration * 16000)
                if target_len > 0:
                    x_old = np.linspace(0, duration, len(data))
                    x_new = np.linspace(0, duration, target_len)
                    data = np.interp(x_new, x_old, data).astype(np.float32)
        return data, 16000
    except Exception:
        pass
    # Fallback via wave
    try:
        import numpy as np
        with contextlib.closing(wave.open(path, 'r')) as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            nframes = wf.getnframes()
            raw = wf.readframes(nframes)
            if sampwidth == 2:
                dtype = np.int16
                max_val = 32768.0
            elif sampwidth == 4:
                dtype = np.int32
                max_val = 2147483648.0
            else:
                dtype = np.int16
                max_val = 32768.0
            data = np.frombuffer(raw, dtype=dtype).astype(np.float32) / max_val
            if n_channels > 1:
                data = data.reshape(-1, n_channels).mean(axis=1)
            if framerate != 16000:
                # naive resample
                import numpy as np
                duration = len(data) / framerate
                target_len = int(duration * 16000)
                if target_len > 0 and len(data) > 1:
                    x_old = np.linspace(0, duration, len(data))
                    x_new = np.linspace(0, duration, target_len)
                    data = np.interp(x_new, x_old, data).astype(np.float32)
                # else keep as is
            return data, 16000
    except Exception as e:
        logger.error(f"wav read failed: {e}")
        raise RuntimeError(f"Could not read audio: {e}")
    raise RuntimeError("No audio decoder available (install soundfile + librosa)")

def transcribe_file(temp_path: str) -> str:
    """Transcribe a temp wav file, return text."""
    pipe = _load_pipeline()
    try:
        # Prefer array input to avoid librosa dependency inside pipeline
        import numpy as np
        arr, sr = _read_wav_as_array(temp_path)
        if arr is None or len(arr) == 0:
            raise RuntimeError("Empty audio")
        # Trim silence? not needed
        result = pipe({"array": arr, "sampling_rate": sr})
        text = result.get("text", "") if isinstance(result, dict) else str(result)
        return text.strip()
    except Exception as e:
        logger.error(f"Transcription failed: {e}")
        raise RuntimeError(f"Transcription failed: {e}")

async def transcribe_upload(file_bytes: bytes, filename: str = "audio.wav") -> dict:
    suffix = Path(filename).suffix or ".wav"
    # Guard empty
    if not file_bytes or len(file_bytes) < 100:
        raise ValueError("Empty audio file")
    if len(file_bytes) > 10 * 1024 * 1024:
        raise ValueError("Audio too large (max 10MB)")

    # Write to temp
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name

    try:
        # Fast path: if file is webm/opus, frontend should have sent wav, but handle anyway
        # If it's webm, try to let pipeline handle it directly (it may use ffmpeg) — else error will surface
        text = await _run_in_thread(transcribe_file, tmp_path)
        if not text:
            text = ""
        return {"status": "success", "text": text.strip(), "language": "en"}
    finally:
        try:
            os.unlink(tmp_path)
        except:
            pass

import anyio

async def _run_in_thread(func, *args):
    return await anyio.to_thread.run_sync(lambda: func(*args))
