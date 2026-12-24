import io
import runpy
import wave
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient


def test_model_browser_lists_supported_files_inside_configured_directory(tmp_path, monkeypatch):
    from sysaware.infrastructure import model_loader
    from sysaware.server import app

    root = tmp_path / "models"
    folder = root / "small"
    folder.mkdir(parents=True)
    (folder / "weights.safetensors").touch()
    (folder / "notes.txt").touch()
    monkeypatch.setattr(model_loader, "ALLOWED_MODEL_DIRS", [str(root)])
    client = TestClient(app)

    roots = client.get("/api/model/files").json()
    assert roots["entries"] == [{"name": "models", "path": str(root), "directory": True}]
    listing = client.get("/api/model/files", params={"directory": str(folder)}).json()
    assert listing["parent"] == str(root)
    assert listing["can_select_directory"]
    assert [entry["name"] for entry in listing["entries"]] == ["weights.safetensors"]
    assert client.get("/api/model/files", params={"directory": str(tmp_path)}).status_code == 403


@pytest.mark.filterwarnings("ignore:.*torch.jit.(script|load).*deprecated:FutureWarning")
def test_deploy_runner_starts_and_returns_flat_inference(tmp_path, monkeypatch):
    from sysaware.core.exporter import export_deployment_artifacts

    torch = pytest.importorskip("torch")
    model = torch.nn.Linear(2, 2, bias=False)
    with torch.no_grad():
        model.weight.copy_(torch.eye(2))
    output = Path(export_deployment_artifacts(
        {"best_config": {"enabled": True, "device": None}, "model_obj": model},
        str(tmp_path / "deployment"),
    ))
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("SYSAWARE_API_KEY", "runner_test_key")
    runner = runpy.run_path(str(output / "runner.py"))
    with TestClient(runner["app"]) as client:
        assert client.get("/health").json()["model_loaded"] is True
        payload = {"data": [1, 2], "shape": [1, 2]}
        assert client.post("/predict", json=payload, headers={"X-API-Key": "wrong"}).status_code == 401
        response = client.post("/predict", json=payload, headers={"X-API-Key": "runner_test_key"})
        assert response.status_code == 200
        assert response.json()["prediction"] == [1.0, 2.0]


def test_weights_only_export_leaves_no_unusable_deployment(tmp_path):
    from sysaware.core.exporter import export_deployment_artifacts

    destination = tmp_path / "deploy"
    with pytest.raises(ValueError, match="runnable PyTorch module"):
        export_deployment_artifacts({"best_config": {}, "model_obj": {}}, str(destination))
    assert not destination.exists()


def test_transcription_rejects_bad_audio_before_loading_model(monkeypatch):
    from sysaware.api.services import voice
    from sysaware.server import app

    pipeline = Mock(return_value=Mock(return_value={"text": "A sentence."}))
    monkeypatch.setattr(voice, "_load_pipeline", pipeline)
    client = TestClient(app)
    response = client.post("/api/transcribe", files={"file": ("audio.wav", b"not audio", "audio/wav")})
    assert response.status_code == 400
    pipeline.assert_not_called()

    recording = io.BytesIO()
    with wave.open(recording, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x01" * 800)
    response = client.post("/api/transcribe", files={"file": ("audio.wav", recording.getvalue(), "audio/wav")})
    assert response.status_code == 200
    assert response.json()["text"] == "A sentence."
    samples = pipeline.return_value.call_args.args[0]
    assert samples["sampling_rate"] == 16000
    assert len(samples["array"]) == 1600


@pytest.mark.parametrize("name, label, params", [
    ("mlx-community/DeepSeek-V3-4bit", "Unknown", 0),
    ("mlx-community/Phi-4-mini-instruct-8bit", "Unknown", 0),
    ("google/gemma-2-27b", "27B", 27_000_000_000),
    ("mlx-community/Qwen2.5-0.5B-Instruct-4bit", "0.5B", 500_000_000),
    ("mistralai/Mixtral-8x7B-v0.1", "8X7B", 56_000_000_000),
    ("google/gemma-3-270m", "270M", 270_000_000),
])
def test_model_size_is_read_from_the_name(name, label, params):
    from sysaware.api.services.models import get_model_size
    from sysaware.infrastructure.clients.lmstudio import LMStudioClient
    from sysaware.infrastructure.clients.ollama import OllamaClient

    assert get_model_size(name) == label
    assert LMStudioClient()._map_to_analysis({"key": name})["num_params"] == params
    assert OllamaClient()._map_to_analysis({"name": name})["num_params"] == params
