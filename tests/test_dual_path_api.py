import pytest
pytest.importorskip("torch")
from fastapi.testclient import TestClient
from sysaware.server import app
import json
import torch

client = TestClient(app)

@pytest.mark.parametrize("dtype, wrapper, expected_types", [
    (torch.float32, None, ["dtype_inefficiency"]),
    (torch.float32, "model_state_dict", ["dtype_inefficiency"]),
    (torch.float16, None, []),
])
def test_diagnose_custom_stream_content(model_checkpoint, dtype, wrapper, expected_types):
    """AC-A3, AC-A4: Test that the diagnostic stream yields data chunks."""
    weights = {"weight": torch.ones((2, 2), dtype=dtype)}
    torch.save({wrapper: weights} if wrapper else weights, model_checkpoint)
    payload = {"model_path": str(model_checkpoint)}
    with client.stream("POST", "/api/diagnose/custom/stream", json=payload) as response:
        assert response.status_code == 200
        events = []
        for line in response.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
        
        assert len(events) > 0
        assert events[0]["status"] == "analyzing"
        assert any(e["status"] == "complete" for e in events)
        assert [finding["type"] for finding in events[-1]["findings"]] == expected_types

def test_local_tuning_stream_remains_a_simulation():
    payload = {
        "model_id": "llama3",
        "source": "local",
        "system_profile": {"device": "cpu", "gpu_vram_gb": 16}
    }
    response = client.post("/api/tune/runtime/stream", json=payload)
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
    assert events[0]["mode"] == "simulation"
    assert events[-1]["status"] == "complete"
    assert events[-1]["mode"] == "simulation"


@pytest.mark.parametrize("runtime, path, data", [
    ("ollama", "/api/chat", {"eval_count": 24}),
    ("lmstudio", "/api/v1/chat", {"stats": {"total_output_tokens": 24}}),
])
def test_runtime_benchmark_measures_returned_tokens(monkeypatch, runtime, path, data):
    from unittest.mock import Mock
    from sysaware.api.helpers import benchmark_runtime_worker
    from sysaware.infrastructure.clients import benchmark

    post = Mock(return_value=Mock(**{"json.return_value": data}))
    monkeypatch.setattr(benchmark.requests, "post", post)
    result = list(benchmark_runtime_worker("fixture-model", runtime, "127.0.0.1", 18801))[-1]

    assert result["mode"] == "benchmark"
    assert [sample["output_tokens"] for sample in result["samples"]] == [24, 48]
    assert post.call_count == 3
    assert all(call.args[0] == f"http://127.0.0.1:18801{path}" for call in post.call_args_list)
    assert all(sample["tokens_per_second"] > 0 for sample in result["samples"])

def test_estimate_inference_hardware_aware():
    """Verify that the estimator correctly identifies Apple Silicon and RAM spill."""
    # Case 1: Apple Silicon
    payload_apple = {
        "hardware_specs": {"gpu_name": "Apple M2 Ultra", "memory_bandwidth_gbps": 800, "vram_gb": 192},
        "model_metadata": {"params_b": 7, "quant_bits": 4}
    }
    response = client.post("/api/estimate/inference", json=payload_apple)
    data = response.json()
    assert data["is_apple"] is True
    assert data["is_ram_spill"] is False

    # Case 2: RAM Spill (Large model on small VRAM)
    payload_spill = {
        "hardware_specs": {"gpu_name": "RTX 3070", "memory_bandwidth_gbps": 448, "vram_gb": 8},
        "model_metadata": {"params_b": 70, "quant_bits": 4} # ~35GB model
    }
    response = client.post("/api/estimate/inference", json=payload_spill)
    data = response.json()
    assert data["is_ram_spill"] is True
    assert data["method"] in {"randomforest-ramspill", "spill-fallback"}

def test_get_recommendations(monkeypatch):
    """Verify that the model recommendations endpoint returns a valid response."""
    from huggingface_hub import HfApi

    monkeypatch.setattr(HfApi, "list_models", lambda *args, **kwargs: [])
    response = client.get("/api/models/recommendations")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert "recommendations" in data
    recs = data["recommendations"]
    assert len(recs) > 0
    
    for r in recs:
        assert "repo_id" in r
        assert "name" in r
        assert "size" in r
        assert "format" in r
        assert "description" in r
        assert "ramNeeded" in r
        assert "link" in r
        assert isinstance(r["ramNeeded"], int)
