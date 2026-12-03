import json

import pytest
from fastapi.testclient import TestClient

torch = pytest.importorskip("torch")


def test_autotune_stream(model_checkpoint):
    from sysaware.server import app

    torch.save({"weight": torch.ones((2, 2))}, model_checkpoint)
    payload = {
        "model_path": str(model_checkpoint),
        "system_profile": {"device": "cpu", "ram_gb": 16},
        "goal": "latency",
    }

    with TestClient(app).stream("POST", "/api/optimize/autotune/stream", json=payload) as response:
        assert response.status_code == 200
        events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]

    assert events[0]["status"] == "starting"
    assert events[-1]["status"] == "complete"
    assert events[-1]["best_config"]["evaluated_candidates"] >= 1
