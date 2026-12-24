import pytest
from pydantic import ValidationError
from sysaware.api.schemas import (
    ErrorDetail,
    JSONResponseEnvelope,
    SSEEventEnvelope,
    AnalyzeRequest,
    PromptRequest,
    ChatRequest,
    BaselineRequest,
)

def test_error_detail_validation():
    # Valid model
    err = ErrorDetail(code="NOT_FOUND", message="Model path not found", details={"path": "/invalid"})
    assert err.code == "NOT_FOUND"
    assert err.message == "Model path not found"
    assert err.details == {"path": "/invalid"}

    # Invalid - missing code
    with pytest.raises(ValidationError):
        ErrorDetail(message="Missing code")

def test_json_response_envelope():
    # Success envelope
    resp = JSONResponseEnvelope(ok=True, data={"result": "success"})
    assert resp.ok is True
    assert resp.data == {"result": "success"}
    assert resp.error is None

    # Error envelope
    err = ErrorDetail(code="OOM", message="Out of memory")
    resp_err = JSONResponseEnvelope(ok=False, error=err)
    assert resp_err.ok is False
    assert resp_err.data is None
    assert resp_err.error.code == "OOM"

def test_sse_event_envelope():
    event = SSEEventEnvelope(status="progress", step="loading", message="50% loaded", data={"pct": 50})
    assert event.status == "progress"
    assert event.step == "loading"
    assert event.message == "50% loaded"
    assert event.data == {"pct": 50}

def test_analyze_request_defaults():
    req = AnalyzeRequest(model_path="/path/to/model")
    assert req.model_path == "/path/to/model"
    assert req.unsafe_load is False

def test_prompt_request_defaults():
    req = PromptRequest(prompt="Hello")
    assert req.prompt == "Hello"
    assert req.intent == "general"

def test_chat_request_defaults():
    req = ChatRequest(messages=[{"role": "user", "content": "hi"}])
    assert req.messages[0].role == "user"
    assert req.model_id is None
    assert req.host == "127.0.0.1"
    assert req.port == 1234
    assert req.stream is True

def test_baseline_request_validation():
    # Invalid - missing system_profile
    with pytest.raises(ValidationError):
        BaselineRequest(model_path="/path/to/model")


@pytest.mark.parametrize("path, override", [
    ("/api/telemetry/ingest", {"memory_mb": float("inf")}),
    ("/api/telemetry/ingest", {"latency_range": [1.0, float("nan")]}),
    ("/api/telemetry/ingest", {"hardware_profile": {"ram_gb": float("nan")}}),
    ("/api/telemetry/heartbeat", {"hardware_profile": {"ram_gb": float("inf")}}),
    ("/api/model/registry", {"reference_latency": 0}),
    ("/api/model/registry", {"reference_latency": float("inf")}),
])
def test_unusable_numbers_are_rejected(path, override):
    import json
    from fastapi.testclient import TestClient
    from sysaware.server import app

    body = {
        "machine_id": "node", "hardware_profile": {}, "goal": "latency", "latency_range": [1.0, 2.0], "memory_mb": 1.0,
        "model_hash": "hash", "model_name": "name", "reference_latency": 1.0, "reference_memory_mb": 1.0,
        **override,
    }
    client = TestClient(app)
    response = client.post(path, content=json.dumps(body), headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert client.get("/api/telemetry/history").status_code == 200
    assert client.get("/api/fleet/active").status_code == 200


@pytest.mark.parametrize("query", ["limit=-1", "limit=0", "limit=501", "offset=-1"])
def test_history_page_is_bounded(query):
    from fastapi.testclient import TestClient
    from sysaware.server import app

    assert TestClient(app).get(f"/api/telemetry/history?{query}").status_code == 422
