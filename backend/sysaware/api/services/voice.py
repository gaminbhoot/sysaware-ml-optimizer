import io
import shutil
import subprocess
import threading
import wave

import anyio
import numpy as np

from sysaware.infrastructure.logging_utils import get_logger

logger = get_logger("sysaware.voice")
MODEL_ID = "openai/whisper-tiny.en"
SAMPLE_RATE = 16000
MAX_SECONDS = 300
_pipe = None
_model_lock = threading.Lock()


class SpeechModelUnavailable(RuntimeError):
    """Whisper could not be initialized."""


def _load_pipeline():
    global _pipe
    with _model_lock:
        if _pipe is None:
            try:
                from transformers import pipeline

                logger.info("Loading Whisper model %s", MODEL_ID)
                _pipe = pipeline(
                    "automatic-speech-recognition", model=MODEL_ID, device="cpu",
                    chunk_length_s=30, ignore_warning=True,
                )
            except Exception as exc:
                logger.error("Whisper initialization failed: %s", exc)
                raise SpeechModelUnavailable("Whisper could not load. Check model download access and try again.") from exc
        return _pipe


def _decode_wav(file_bytes: bytes) -> np.ndarray:
    try:
        with wave.open(io.BytesIO(file_bytes), "rb") as wav:
            rate = wav.getframerate()
            frames = wav.getnframes()
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            if not 0 < frames <= rate * MAX_SECONDS:
                raise ValueError("Audio must contain up to five minutes of samples.")
            raw = wav.readframes(frames)
        if len(raw) != frames * channels * width:
            raise ValueError("Invalid or truncated WAV audio.")
        if width == 1:
            samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) / 128
        elif width == 3:
            data = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
            packed = data[:, 0] | (data[:, 1] << 8) | (data[:, 2] << 16)
            samples = ((packed ^ 0x800000) - 0x800000).astype(np.float32) / 8388608
        else:
            samples = np.frombuffer(raw, dtype=f"<i{width}").astype(np.float32)
            samples /= 2 ** (8 * width - 1)
        mono = samples.reshape(-1, channels).mean(axis=1)
        if rate == SAMPLE_RATE:
            return mono
        target = np.arange(max(1, round(len(mono) * SAMPLE_RATE / rate))) * rate / SAMPLE_RATE
        return np.asarray(np.interp(target, np.arange(len(mono)), mono), dtype=np.float32)
    except (wave.Error, EOFError) as exc:
        raise ValueError("Invalid WAV audio.") from exc


def _decode_recording(file_bytes: bytes, filename: str) -> np.ndarray:
    if file_bytes.startswith(b"RIFF") or filename.lower().endswith(".wav"):
        return _decode_wav(file_bytes)
    if not filename.lower().endswith(".webm"):
        raise ValueError("Upload PCM WAV or WebM audio.")
    if shutil.which("ffmpeg") is None:
        raise ValueError("This audio format requires FFmpeg on the server. Upload PCM WAV instead.")
    try:
        decoded = subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-protocol_whitelist", "pipe",
             "-f", "matroska", "-i", "pipe:0", "-t", str(MAX_SECONDS), "-vn",
             "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "pipe:1"],
            input=file_bytes, capture_output=True, check=True, timeout=20,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise ValueError("Could not decode this audio recording.") from exc
    if not decoded.stdout:
        raise ValueError("Empty audio recording.")
    return np.frombuffer(decoded.stdout, dtype="<f4").copy()


def _transcribe(file_bytes: bytes, filename: str) -> str:
    samples = _decode_recording(file_bytes, filename)
    if not np.any(samples):
        return ""
    pipeline = _load_pipeline()
    result = pipeline({"array": samples, "sampling_rate": SAMPLE_RATE})
    if not isinstance(result, dict):
        raise RuntimeError("Whisper did not return a transcript.")
    return str(result.get("text", "")).strip()


async def transcribe_upload(file_bytes: bytes, filename: str = "audio.wav") -> dict:
    if not file_bytes:
        raise ValueError("Empty audio file.")
    if len(file_bytes) > 10 * 1024 * 1024:
        raise ValueError("Audio exceeds the 10 MB upload limit.")
    text = await anyio.to_thread.run_sync(_transcribe, file_bytes, filename)
    return {"status": "success", "text": text, "language": "en"}
