import json
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, FiniteFloat

def _require_finite(value: dict) -> dict:
    json.dumps(value, allow_nan=False)
    return value

# Python's JSON parser accepts NaN and Infinity, but responses cannot encode them.
FiniteDict = Annotated[dict, AfterValidator(_require_finite)]

class AnalyzeRequest(BaseModel):
    model_path: str
    unsafe_load: bool = False

class BaselineRequest(BaseModel):
    model_path: str
    system_profile: dict

class StrategyRequest(BaseModel):
    system_profile: dict
    goal: str
    model_analysis: dict | None = None

class PromptRequest(BaseModel):
    prompt: str
    intent: str = "general"

class AutotuneRequest(BaseModel):
    model_path: str
    system_profile: dict
    goal: str
    unsafe_load: bool = False

class HeartbeatRequest(BaseModel):
    machine_id: str
    hardware_profile: FiniteDict | None = None
    status: str | None = "idle"

class BlacklistEntry(BaseModel):
    machine_id: str
    backend: str
    reason: str

class JoinRequest(BaseModel):
    machine_id: str

class TelemetryReport(BaseModel):
    machine_id: str
    model_hash: str = "unknown"
    hardware_profile: FiniteDict
    goal: str
    latency_range: list[FiniteFloat]
    memory_mb: FiniteFloat
    decode_tokens_per_sec: FiniteFloat | None = None
    prefill_latency_ms: FiniteFloat | None = None
    report_id: UUID | None = None
    recorded_at: AwareDatetime | None = None

class ModelRegisterRequest(BaseModel):
    model_hash: str
    model_name: str
    reference_latency: Annotated[FiniteFloat, Field(gt=0)]
    reference_memory_mb: FiniteFloat
    reference_throughput: FiniteFloat = 0.0
    metadata: dict | None = None

class DriftRequest(BaseModel):
    model_hash: str
    current_latency: FiniteFloat
    current_throughput: FiniteFloat | None = None

class LMStudioSyncRequest(BaseModel):
    host: str = "127.0.0.1"
    port: int = 1234
    model_id: str | None = None

class ModelLoadRequest(BaseModel):
    model_id: str
    host: str = "127.0.0.1"
    port: int = 1234

class UnloadRequest(BaseModel):
    model_id: str | None = None
    host: str = "127.0.0.1"
    port: int = 1234

class OllamaSyncRequest(BaseModel):
    host: str = "127.0.0.1"
    port: int = 11434
    model_id: str | None = None

class OllamaLoadRequest(BaseModel):
    model_id: str
    host: str = "127.0.0.1"
    port: int = 11434

class OllamaUnloadRequest(BaseModel):
    model_id: str | None = None
    host: str = "127.0.0.1"
    port: int = 11434

class DiagnosticRequest(BaseModel):
    model_path: str
    unsafe_load: bool = False

class RuntimeTuneRequest(BaseModel):
    model_id: str
    source: str  # lms, ollama, olx
    system_profile: dict
    host: str = "127.0.0.1"
    port: int | None = None

class InferenceEstimateRequest(BaseModel):
    hardware_specs: dict
    model_metadata: dict

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    model_id: str | None = None
    host: str = "127.0.0.1"
    port: int = 1234
    stream: bool = True
    runtime: Literal["lmstudio", "ollama"] | None = None
